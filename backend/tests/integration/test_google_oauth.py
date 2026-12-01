from __future__ import annotations

import asyncio
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
from fastapi import FastAPI

from core.database import DatabaseManager
from core.security import hash_password
from main import create_app
from services.storage_service import ProfileStorageService
from tests.conftest import FakeEmailService, make_test_settings, register_and_verify_user


class MockGoogleTransport(httpx.AsyncBaseTransport):
    def __init__(self, handler):
        self._handler = handler

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        return await self._handler(request)


@pytest.mark.integration
async def test_google_oauth_status_disabled_and_login_flow(
    client: httpx.AsyncClient,
    app_instance: FastAPI,
    mongo_db_manager: DatabaseManager,
    fake_email_service: FakeEmailService,
    tmp_path,
) -> None:
    # Status when configured
    st = await client.get("/auth/google/status")
    assert st.status_code == 200
    assert st.json()["configured"] is True

    # Start OAuth login -> redirects to Google with state, PKCE challenge, nonce & oauth_tx cookie
    login_redirect = await client.get("/auth/google/login", follow_redirects=False)
    assert login_redirect.status_code == 302
    assert "no-store" in login_redirect.headers.get("cache-control", "")
    assert login_redirect.cookies.get("plannex_oauth_tx")
    loc = urlparse(login_redirect.headers["location"])
    assert loc.netloc == "accounts.google.com"
    q = parse_qs(loc.query)
    state = q["state"][0]
    nonce = q["nonce"][0]
    assert q["code_challenge_method"][0] == "S256"

    # Configure mock token endpoint and mock ID token verifier
    async def mock_token_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"access_token": "ga-unused", "id_token": "mock-id-tok"})

    app_instance.state.google_http_client = httpx.AsyncClient(
        transport=MockGoogleTransport(mock_token_handler)
    )
    app_instance.state.google_id_token_verifier = lambda tok, aud: {
        "iss": "https://accounts.google.com",
        "aud": aud,
        "sub": "google-sub-001",
        "email": "guser@example.com",
        "email_verified": True,
        "name": "Google User",
        "picture": "https://example.com/pic.jpg",
        "nonce": nonce,
    }

    cb = await client.get(
        f"/auth/google/callback?code=auth-code-123&state={state}", follow_redirects=False
    )
    assert cb.status_code == 302
    cb_loc = urlparse(cb.headers["location"])
    assert cb_loc.path == "/auth/callback"
    cb_q = parse_qs(cb_loc.query)
    assert "token" not in cb_q  # Never put JWT in redirect query string
    handoff_code = cb_q["code"][0]

    # Reusing same OAuth state fails
    cb_replay = await client.get(
        f"/auth/google/callback?code=auth-code-123&state={state}", follow_redirects=False
    )
    assert "error=" in cb_replay.headers["location"]

    # Exchange single-use handoff code for session tokens
    ex = await client.post("/auth/google/exchange", json={"code": handoff_code})
    assert ex.status_code == 200
    toks = ex.json()
    me = await client.get("/users/me", headers={"Authorization": f"Bearer {toks['access_token']}"})
    assert me.status_code == 200
    assert me.json()["email"] == "guser@example.com"
    assert me.json()["email_verified"] is True

    # Reusing handoff code fails
    ex_replay = await client.post("/auth/google/exchange", json={"code": handoff_code})
    assert ex_replay.status_code == 400

    await app_instance.state.google_http_client.aclose()

    # Disabled Google OAuth returns 503 on login
    disabled_settings = make_test_settings(
        db_name=mongo_db_manager.settings.database_name,
        upload_dir=tmp_path / "uploads2",
        google_oauth_enabled=False,
    )
    disabled_app = create_app(
        settings=disabled_settings,
        db_manager=mongo_db_manager,
        email_service=fake_email_service,
        storage_service=ProfileStorageService(disabled_settings),
    )
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=disabled_app), base_url="http://testserver"
    ) as dac:
        assert (await dac.get("/auth/google/status")).json()["configured"] is False
        assert (await dac.get("/auth/google/login")).status_code == 503


@pytest.mark.integration
async def test_google_oauth_rejects_bad_claims_consent_denied_timeout_and_silent_linking(
    client: httpx.AsyncClient,
    app_instance: FastAPI,
    fake_email_service: FakeEmailService,
    mongo_db_manager: DatabaseManager,
) -> None:
    # Consent denied
    denied = await client.get("/auth/google/callback?error=access_denied", follow_redirects=False)
    assert denied.status_code == 302
    assert "/login?error=" in denied.headers["location"]

    # Pre-register local password user with matching email
    auth = await register_and_verify_user(
        client, fake_email_service, username="localuser", email="victim@example.com"
    )

    # Start Google flow
    login_redirect = await client.get("/auth/google/login", follow_redirects=False)
    q = parse_qs(urlparse(login_redirect.headers["location"]).query)
    state, nonce = q["state"][0], q["nonce"][0]

    async def ok_token(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"access_token": "x", "id_token": "tok"})

    app_instance.state.google_http_client = httpx.AsyncClient(transport=MockGoogleTransport(ok_token))
    # Valid Google token with same email as local password user -> MUST NOT silently link!
    app_instance.state.google_id_token_verifier = lambda tok, aud: {
        "iss": "https://accounts.google.com",
        "aud": aud,
        "sub": "google-attacker-sub",
        "email": "victim@example.com",
        "email_verified": True,
        "nonce": nonce,
    }
    cb_link_block = await client.get(
        f"/auth/google/callback?code=c1&state={state}", follow_redirects=False
    )
    assert cb_link_block.status_code == 302
    assert "/login?error=" in cb_link_block.headers["location"]

    # Explicit authenticated account linking succeeds when email matches
    link_res = await client.post(
        "/auth/google/link",
        json={"id_token": "tok-valid-mobile-link-length-0123456789"},
        headers=auth["headers"],
    )
    assert link_res.status_code == 200
    assert link_res.json()["auth_provider"] == "local+google"

    # Unverified email in Google claims rejected
    q2 = parse_qs(
        urlparse(
            (await client.get("/auth/google/login", follow_redirects=False)).headers["location"]
        ).query
    )
    app_instance.state.google_id_token_verifier = lambda tok, aud: {
        "iss": "https://accounts.google.com",
        "aud": aud,
        "sub": "sub-unverified",
        "email": "unver@example.com",
        "email_verified": False,
        "nonce": q2["nonce"][0],
    }
    cb_unver = await client.get(
        f"/auth/google/callback?code=c2&state={q2['state'][0]}", follow_redirects=False
    )
    assert "/login?error=" in cb_unver.headers["location"]

    # Wrong nonce rejected
    q3 = parse_qs(
        urlparse(
            (await client.get("/auth/google/login", follow_redirects=False)).headers["location"]
        ).query
    )
    app_instance.state.google_id_token_verifier = lambda tok, aud: {
        "iss": "https://accounts.google.com",
        "aud": aud,
        "sub": "sub-badnonce",
        "email": "ok@example.com",
        "email_verified": True,
        "nonce": "wrong-nonce",
    }
    cb_nonce = await client.get(
        f"/auth/google/callback?code=c3&state={q3['state'][0]}", follow_redirects=False
    )
    assert "/login?error=" in cb_nonce.headers["location"]

    # Timeout from Google token endpoint handled safely
    q4 = parse_qs(
        urlparse(
            (await client.get("/auth/google/login", follow_redirects=False)).headers["location"]
        ).query
    )

    async def timeout_handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timeout")

    await app_instance.state.google_http_client.aclose()
    app_instance.state.google_http_client = httpx.AsyncClient(
        transport=MockGoogleTransport(timeout_handler)
    )
    cb_to = await client.get(
        f"/auth/google/callback?code=c4&state={q4['state'][0]}", follow_redirects=False
    )
    assert "/login?error=" in cb_to.headers["location"]
    await app_instance.state.google_http_client.aclose()


@pytest.mark.integration
async def test_google_mobile_auth_audience_validation_and_username_collision_race(
    client: httpx.AsyncClient,
    app_instance: FastAPI,
    mongo_db_manager: DatabaseManager,
) -> None:
    # Seed an existing user colliding on base username "alex"
    await mongo_db_manager.users.insert_one(
        {
            "username": "alex",
            "email": "existing-alex@other.com",
            "hashed_password": hash_password("Pass12345"),
            "email_verified": True,
            "token_version": 0,
            "is_active": True,
        }
    )

    def mobile_verifier(tok: str, allowed_auds):
        if tok == "bad-audience-token-0123456789":
            raise ValueError("Invalid audience")
        assert "test-mobile-client-id.apps.googleusercontent.com" in allowed_auds
        return {
            "iss": "https://accounts.google.com",
            "aud": "test-mobile-client-id.apps.googleusercontent.com",
            "sub": "mobile-sub-alex",
            "email": "alex@gmail.com",
            "email_verified": True,
            "name": "Alex",
        }

    app_instance.state.google_id_token_verifier = mobile_verifier

    bad = await client.post("/auth/google/mobile", json={"id_token": "bad-audience-token-0123456789"})
    assert bad.status_code == 401

    # Concurrent mobile logins for the same new Google sub create exactly 1 user with collision-safe username
    r1, r2 = await asyncio.gather(
        client.post("/auth/google/mobile", json={"id_token": "valid-mobile-token-0123456789"}),
        client.post("/auth/google/mobile", json={"id_token": "valid-mobile-token-0123456789"}),
    )
    assert r1.status_code == 200
    assert r2.status_code == 200
    assert await mongo_db_manager.users.count_documents({"google_id": "mobile-sub-alex"}) == 1
    created = await mongo_db_manager.users.find_one({"google_id": "mobile-sub-alex"})
    assert created is not None and created["username"].startswith("alex_")


@pytest.mark.integration
async def test_google_oauth_browser_tx_binding_prevents_cross_browser_csrf(
    client: httpx.AsyncClient,
    app_instance: FastAPI,
) -> None:
    async def ok_tok(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"access_token": "tok", "id_token": "id-tok"})

    app_instance.state.google_http_client = httpx.AsyncClient(transport=MockGoogleTransport(ok_tok))
    try:
        # 1. Start login in victim browser; callback from attacker browser (no plannex_oauth_tx cookie) fails
        r_start1 = await client.get("/auth/google/login", follow_redirects=False)
        q1 = parse_qs(urlparse(r_start1.headers["location"]).query)
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app_instance), base_url="http://testserver"
        ) as attacker_client:
            cb_csrf = await attacker_client.get(
                f"/auth/google/callback?code=c1&state={q1['state'][0]}", follow_redirects=False
            )
            assert cb_csrf.status_code == 302
            assert "/login?error=" in cb_csrf.headers["location"]

            # 2. Callback in victim browser issues handoff code, but attacker cannot exchange it without cookie
            r_start2 = await client.get("/auth/google/login", follow_redirects=False)
            q2 = parse_qs(urlparse(r_start2.headers["location"]).query)
            app_instance.state.google_id_token_verifier = lambda tok, aud: {
                "iss": "https://accounts.google.com",
                "aud": aud,
                "sub": "sub-tx-bound",
                "email": "txbound@example.com",
                "email_verified": True,
                "nonce": q2["nonce"][0],
            }
            cb_ok = await client.get(
                f"/auth/google/callback?code=c2&state={q2['state'][0]}", follow_redirects=False
            )
            assert cb_ok.status_code == 302
            handoff_code = parse_qs(urlparse(cb_ok.headers["location"]).query)["code"][0]

            stolen_exchange = await attacker_client.post(
                "/auth/google/exchange", json={"code": handoff_code}
            )
            assert stolen_exchange.status_code == 403

            # Legitimate initiating browser succeeds in exchanging the intact handoff code
            good_exchange = await client.post(
                "/auth/google/exchange",
                json={"code": handoff_code},
                headers={"Origin": "http://localhost:3000", "X-Auth-Transport": "cookie"},
            )
            assert good_exchange.status_code == 200
            assert "refresh_token" not in good_exchange.json()
            assert "no-store" in good_exchange.headers.get("cache-control", "")
    finally:
        await app_instance.state.google_http_client.aclose()


@pytest.mark.integration
async def test_google_user_resolution_race_and_security_invariants(
    client: httpx.AsyncClient,
    app_instance: FastAPI,
    fake_email_service: FakeEmailService,
    mongo_db_manager: DatabaseManager,
    monkeypatch,
) -> None:
    from fastapi import HTTPException

    from services.auth_service import _find_or_create_google_user

    # 1. Deterministic interleave: concurrent insert occurs between google_id lookup and email lookup
    real_find_one = mongo_db_manager.users.find_one
    triggered = False

    async def delayed_find_one(filter_doc, *args, **kwargs):
        nonlocal triggered
        if filter_doc == {"email": "raced_sub@example.com"} and not triggered:
            triggered = True
            await mongo_db_manager.users.insert_one(
                {
                    "username": "raced_sub",
                    "email": "raced_sub@example.com",
                    "hashed_password": "",
                    "auth_provider": "google",
                    "google_id": "sub-race-deterministic",
                    "email_verified": True,
                    "legacy_unverified": False,
                    "is_active": True,
                }
            )
        return await real_find_one(filter_doc, *args, **kwargs)

    monkeypatch.setattr(mongo_db_manager.users, "find_one", delayed_find_one)
    resolved = await _find_or_create_google_user(
        mongo_db_manager,
        google_sub="sub-race-deterministic",
        email="raced_sub@example.com",
        email_verified=True,
        full_name="Raced Sub",
        picture_url=None,
    )
    assert resolved["google_id"] == "sub-race-deterministic"
    monkeypatch.undo()

    # 2. Same email with different google_sub -> 409 Conflict
    with pytest.raises(HTTPException) as exc_diff_sub:
        await _find_or_create_google_user(
            mongo_db_manager,
            google_sub="sub-attacker-other",
            email="raced_sub@example.com",
            email_verified=True,
            full_name="Attacker",
            picture_url=None,
        )
    assert exc_diff_sub.value.status_code == 409

    # 3. Google-linked account whose Google email differs from stored PlanNex email does NOT auto-verify stored email
    await mongo_db_manager.users.insert_one(
        {
            "username": "diff_mail_g",
            "email": "stored-unverified@example.com",
            "hashed_password": "",
            "auth_provider": "google",
            "google_id": "sub-diff-email",
            "email_verified": False,
            "legacy_unverified": True,
            "is_active": True,
        }
    )
    resolved_diff = await _find_or_create_google_user(
        mongo_db_manager,
        google_sub="sub-diff-email",
        email="google-primary@gmail.com",
        email_verified=True,
        full_name="Diff Mail",
        picture_url=None,
    )
    assert resolved_diff["email_verified"] is False

    # 4. Disabled account encountering Google login & DuplicateKeyError recovery -> 403 Forbidden
    await mongo_db_manager.users.insert_one(
        {
            "username": "disabled_g",
            "email": "disabled_g@example.com",
            "hashed_password": "",
            "auth_provider": "google",
            "google_id": "sub-disabled-g",
            "email_verified": True,
            "is_active": False,
        }
    )
    with pytest.raises(HTTPException) as exc_dis:
        await _find_or_create_google_user(
            mongo_db_manager,
            google_sub="sub-disabled-g",
            email="disabled_g@example.com",
            email_verified=True,
            full_name=None,
            picture_url=None,
        )
    assert exc_dis.value.status_code == 403

    # 5. Deterministic DuplicateKeyError recovery when concurrent same-sub insert wins
    from pymongo.errors import DuplicateKeyError

    await mongo_db_manager.users.insert_one(
        {
            "username": "dup_g",
            "email": "dup_g@example.com",
            "hashed_password": "",
            "auth_provider": "google",
            "google_id": "sub-dup-rec",
            "email_verified": True,
            "is_active": True,
        }
    )
    find_calls = 0

    async def dup_race_find(filter_doc, *args, **kwargs):
        nonlocal find_calls
        if find_calls < 2 and (filter_doc == {"google_id": "sub-dup-rec"} or "$or" in filter_doc):
            find_calls += 1
            return None
        return await real_find_one(filter_doc, *args, **kwargs)

    async def dup_insert(*args, **kwargs):
        raise DuplicateKeyError("dup email race")

    monkeypatch.setattr(mongo_db_manager.users, "find_one", dup_race_find)
    monkeypatch.setattr(mongo_db_manager.users, "insert_one", dup_insert)
    recovered = await _find_or_create_google_user(
        mongo_db_manager,
        google_sub="sub-dup-rec",
        email="dup_g@example.com",
        email_verified=True,
        full_name="Dup Rec",
        picture_url=None,
    )
    assert recovered["google_id"] == "sub-dup-rec"
    monkeypatch.undo()

    # 6. Pending email claimed by another user blocks registration on that email
    auth_u = await register_and_verify_user(
        client, fake_email_service, username="pend_owner", email="pendowner@example.com"
    )
    upd = await client.put(
        "/users/update",
        json={"email": "reserved_pending@example.com", "old_password": "SecurePass123"},
        headers=auth_u["headers"],
    )
    assert upd.status_code == 200
    reg_conflict = await client.post(
        "/register",
        json={
            "username": "new_claimer",
            "email": "reserved_pending@example.com",
            "password": "Password123!",
        },
    )
    assert reg_conflict.status_code == 409
