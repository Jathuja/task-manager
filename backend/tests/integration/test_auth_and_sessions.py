from __future__ import annotations

import asyncio
from datetime import timedelta

import bcrypt
import httpx
import pytest
from fastapi import FastAPI

from core.config import Settings
from core.database import DatabaseManager
from core.security import create_access_token, hash_token, utcnow
from main import create_app
from services.storage_service import ProfileStorageService
from tests.conftest import FakeEmailService, make_test_settings, register_and_verify_user


@pytest.mark.integration
async def test_registration_verification_login_and_concurrency(
    client: httpx.AsyncClient,
    fake_email_service: FakeEmailService,
    mongo_db_manager: DatabaseManager,
) -> None:
    # Unverified newly registered user cannot log in yet
    reg = await client.post(
        "/register",
        json={"username": "Alice_01", "email": "ALICE@Example.com", "password": "Password123!"},
    )
    assert reg.status_code == 201
    body = reg.json()
    assert body["username"] == "Alice_01"
    assert body["email"] == "alice@example.com"
    assert body["email_verified"] is False
    assert "hashed_password" not in body

    blocked = await client.post("/login", data={"username": "Alice_01", "password": "Password123!"})
    assert blocked.status_code == 403

    # Verify via token and reuse fails
    token = fake_email_service.sent[-1].extract_token()
    assert token is not None
    ver = await client.post("/auth/verify-email", json={"token": token})
    assert ver.status_code == 200
    assert ver.json()["email_verified"] is True

    reused = await client.post("/auth/verify-email", json={"token": token})
    assert reused.status_code == 400

    # Login succeeds
    login = await client.post("/login", data={"username": "Alice_01", "password": "Password123!"})
    assert login.status_code == 200
    tokens = login.json()
    assert tokens["token_type"] == "bearer"
    assert tokens["access_token"]
    assert tokens["refresh_token"]

    # Duplicate username & email prevented
    dup_u = await client.post(
        "/register",
        json={"username": "Alice_01", "email": "other@example.com", "password": "Password123!"},
    )
    assert dup_u.status_code == 409

    dup_e = await client.post(
        "/register",
        json={"username": "Bob_02", "email": "ALICE@example.com", "password": "Password123!"},
    )
    assert dup_e.status_code == 409

    # Concurrent duplicate registration race: exactly one succeeds
    r1, r2 = await asyncio.gather(
        client.post(
            "/register",
            json={"username": "racer1", "email": "racer@example.com", "password": "Password123!"},
        ),
        client.post(
            "/register",
            json={"username": "racer1", "email": "racer@example.com", "password": "Password123!"},
        ),
    )
    assert sorted([r1.status_code, r2.status_code]) == [201, 409]
    assert await mongo_db_manager.users.count_documents({"username": "racer1"}) == 1


@pytest.mark.integration
async def test_registration_rolls_back_when_email_delivery_fails(
    client: httpx.AsyncClient,
    fake_email_service: FakeEmailService,
    mongo_db_manager: DatabaseManager,
) -> None:
    fake_email_service.should_fail = True
    res = await client.post(
        "/register",
        json={"username": "bobfail", "email": "bobfail@example.com", "password": "Password123!"},
    )
    assert res.status_code == 503
    assert await mongo_db_manager.users.find_one({"username": "bobfail"}) is None


@pytest.mark.integration
async def test_resend_verification_and_expired_token(
    client: httpx.AsyncClient,
    fake_email_service: FakeEmailService,
    mongo_db_manager: DatabaseManager,
) -> None:
    await client.post(
        "/register",
        json={"username": "carol", "email": "carol@example.com", "password": "Password123!"},
    )
    first_token = fake_email_service.sent[-1].extract_token()
    assert first_token

    # Force expiration in DB
    await mongo_db_manager.auth_tokens.update_one(
        {"token_hash": hash_token(first_token)},
        {"$set": {"expires_at": utcnow() - timedelta(minutes=1)}},
    )
    exp_res = await client.post("/auth/verify-email", json={"token": first_token})
    assert exp_res.status_code == 400

    # Resend generates fresh valid token
    resend_res = await client.post("/auth/resend-verification", json={"email": "carol@example.com"})
    assert resend_res.status_code == 200
    second_token = fake_email_service.sent[-1].extract_token()
    assert second_token and second_token != first_token

    # GET /auth/verify-email redirects to frontend confirmation page WITHOUT consuming token (scanner-safe)
    prefetch_res = await client.get(f"/auth/verify-email?token={second_token}", follow_redirects=False)
    assert prefetch_res.status_code == 302
    assert "no-store" in prefetch_res.headers.get("cache-control", "")
    assert "/verify-email?token=" in prefetch_res.headers["location"]
    carol_before = await mongo_db_manager.users.find_one({"username": "carol"})
    assert carol_before is not None and carol_before["email_verified"] is False

    # Explicit POST confirms verification and consumes token once
    ver_res = await client.post("/auth/verify-email", json={"token": second_token})
    assert ver_res.status_code == 200
    assert ver_res.json()["email_verified"] is True
    assert (await client.post("/auth/verify-email", json={"token": second_token})).status_code == 400


@pytest.mark.integration
async def test_login_handles_legacy_bcrypt_google_only_and_malformed_hashes(
    client: httpx.AsyncClient,
    mongo_db_manager: DatabaseManager,
) -> None:
    # Legacy bcrypt user with legacy_unverified=True can still log in without lockout and upgrades to Argon2id
    bcrypt_hash = bcrypt.hashpw(b"LegacySecret99", bcrypt.gensalt()).decode("utf-8")
    await mongo_db_manager.users.insert_one(
        {
            "username": "legacyuser",
            "email": "legacy@example.com",
            "hashed_password": bcrypt_hash,
            "email_verified": False,
            "legacy_unverified": True,
            "token_version": 0,
            "is_active": True,
            "auth_provider": "local",
        }
    )
    res_legacy = await client.post(
        "/login", data={"username": "legacyuser", "password": "LegacySecret99"}
    )
    assert res_legacy.status_code == 200
    upgraded = await mongo_db_manager.users.find_one({"username": "legacyuser"})
    assert upgraded is not None
    assert upgraded["hashed_password"].startswith("$argon2")
    assert upgraded["email_verified"] is False

    # Google-only user (empty hashed_password) and malformed hash user return 401, never 500
    await mongo_db_manager.users.insert_many(
        [
            {
                "username": "googleonly",
                "email": "gonly@example.com",
                "hashed_password": "",
                "google_id": "g-sub-999",
                "email_verified": True,
                "token_version": 0,
                "is_active": True,
                "auth_provider": "google",
            },
            {
                "username": "badhash",
                "email": "badhash@example.com",
                "hashed_password": "corrupted-non-hash",
                "email_verified": True,
                "token_version": 0,
                "is_active": True,
                "auth_provider": "local",
            },
        ]
    )
    for uname in ("googleonly", "badhash", "nonexistent"):
        r = await client.post("/login", data={"username": uname, "password": "AnyPassword123"})
        assert r.status_code == 401


@pytest.mark.integration
async def test_refresh_rotation_reuse_detection_and_logout_revocation(
    client: httpx.AsyncClient,
    fake_email_service: FakeEmailService,
    test_settings: Settings,
) -> None:
    auth = await register_and_verify_user(client, fake_email_service)
    r1 = auth["refresh_token"]

    # Rotate refresh token
    ref_res = await client.post("/auth/refresh", json={"refresh_token": r1})
    assert ref_res.status_code == 200
    r2 = ref_res.json()["refresh_token"]
    a2 = ref_res.json()["access_token"]
    assert r2 != r1

    # Reusing already rotated r1 triggers family revocation -> 401, and r2 is now revoked too
    reuse_res = await client.post("/auth/refresh", json={"refresh_token": r1})
    assert reuse_res.status_code == 401

    after_reuse_r2 = await client.post("/auth/refresh", json={"refresh_token": r2})
    assert after_reuse_r2.status_code == 401

    # Access token belonging to revoked family is immediately rejected
    me_revoked = await client.get("/users/me", headers={"Authorization": f"Bearer {a2}"})
    assert me_revoked.status_code == 401

    # New login -> logout immediately revokes access token and refresh token
    login2 = await client.post("/login", data={"username": "alice", "password": "SecurePass123"})
    assert login2.status_code == 200
    t2 = login2.json()
    headers2 = {"Authorization": f"Bearer {t2['access_token']}"}
    assert (await client.get("/users/me", headers=headers2)).status_code == 200

    logout_res = await client.post("/auth/logout", json={}, headers=headers2)
    assert logout_res.status_code == 200
    assert (await client.get("/users/me", headers=headers2)).status_code == 401
    assert (
        await client.post("/auth/refresh", json={"refresh_token": t2["refresh_token"]})
    ).status_code == 401

    # Expired JWT access token rejected
    expired_jwt = create_access_token(
        user_id="507f1f77bcf86cd799439011",
        username="alice",
        session_id="missing",
        token_version=0,
        settings=test_settings,
        expires_delta=timedelta(seconds=-5),
    )
    assert (
        await client.get("/users/me", headers={"Authorization": f"Bearer {expired_jwt}"})
    ).status_code == 401


@pytest.mark.integration
async def test_login_rate_limiting_enforced(
    mongo_db_manager: DatabaseManager,
    fake_email_service: FakeEmailService,
    tmp_path,
) -> None:
    limited_settings = make_test_settings(
        db_name=mongo_db_manager.settings.database_name,
        upload_dir=tmp_path / "uploads",
        rate_limit_enabled=True,
    )
    app: FastAPI = create_app(
        settings=limited_settings,
        db_manager=mongo_db_manager,
        email_service=fake_email_service,
        storage_service=ProfileStorageService(limited_settings),
    )
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as ac:
        for _ in range(15):
            r = await ac.post("/login", data={"username": "nobody", "password": "wrong"})
            assert r.status_code == 401
        blocked = await ac.post("/login", data={"username": "nobody", "password": "wrong"})
        assert blocked.status_code == 429
        assert "Retry-After" in blocked.headers


@pytest.mark.integration
async def test_cookie_transport_hides_json_refresh_and_bounds_history_and_races(
    client: httpx.AsyncClient,
    app_instance: FastAPI,
    fake_email_service: FakeEmailService,
    mongo_db_manager: DatabaseManager,
    test_settings: Settings,
) -> None:
    await register_and_verify_user(
        client, fake_email_service, username="cookieuser", email="cookie@example.com"
    )

    # Browser login with Origin omits refresh_token from JSON body, sets HttpOnly cookie & no-store
    browser_login = await client.post(
        "/login",
        data={"username": "cookieuser", "password": "SecurePass123"},
        headers={"Origin": "http://localhost:3000", "X-Auth-Transport": "cookie"},
    )
    assert browser_login.status_code == 200
    assert "no-store" in browser_login.headers.get("cache-control", "")
    assert "refresh_token" not in browser_login.json()
    assert browser_login.cookies.get("plannex_refresh_token")

    # Cookie-based refresh with disallowed Origin is rejected
    bad_origin = await client.post("/auth/refresh", headers={"Origin": "https://evil.example"})
    assert bad_origin.status_code == 403

    # Rotate 5 times via cookie-only transport (within HTTP rate limit)
    for _ in range(5):
        ref = await client.post(
            "/auth/refresh",
            headers={"Origin": "http://localhost:3000", "X-Auth-Transport": "cookie"},
        )
        assert ref.status_code == 200
        assert "no-store" in ref.headers.get("cache-control", "")
        assert "refresh_token" not in ref.json()

    # Rotate 55 more times at service layer and verify previous_refresh_hashes stays bounded to 50
    from services import auth_service

    ws_manager = app_instance.state.ws_manager
    json_login = await client.post(
        "/login",
        data={"username": "cookieuser", "password": "SecurePass123"},
        headers={"X-Auth-Transport": "json"},
    )
    assert json_login.status_code == 200
    first_refresh = json_login.json()["refresh_token"]
    cur_refresh = first_refresh
    for _ in range(55):
        rotated = await auth_service.refresh_session_tokens(
            mongo_db_manager, test_settings, ws_manager, raw_refresh_token=cur_refresh
        )
        assert rotated.refresh_token
        cur_refresh = rotated.refresh_token

    sessions = await mongo_db_manager.sessions.find(
        {"username": "cookieuser", "revoked_at": None}
    ).to_list(length=10)
    assert len(sessions) >= 1
    latest_session = max(sessions, key=lambda s: len(s.get("previous_refresh_hashes", [])))
    assert len(latest_session["previous_refresh_hashes"]) == 50

    # Replaying first_refresh (evicted from the 50-entry slice) STILL triggers TTL-backed family revocation
    replay_old = await client.post("/auth/refresh", json={"refresh_token": first_refresh})
    assert replay_old.status_code == 401
    after_old_replay = await client.post("/auth/refresh", json={"refresh_token": cur_refresh})
    assert after_old_replay.status_code == 401

    # Concurrent refresh race on same JSON refresh token cannot yield two active tokens
    race_login = await client.post(
        "/login",
        data={"username": "cookieuser", "password": "SecurePass123"},
        headers={"X-Auth-Transport": "json"},
    )
    assert race_login.status_code == 200
    race_tok = race_login.json()["refresh_token"]
    r_a, r_b = await asyncio.gather(
        client.post("/auth/refresh", json={"refresh_token": race_tok}),
        client.post("/auth/refresh", json={"refresh_token": race_tok}),
    )
    assert sorted([r_a.status_code, r_b.status_code]) == [200, 401]
