from __future__ import annotations

import asyncio
import io
from datetime import timedelta

import httpx
import pytest
from PIL import Image
from pymongo.errors import PyMongoError

from core.database import DatabaseManager
from core.security import hash_token, utcnow
from tests.conftest import FakeEmailService, register_and_verify_user


def _make_png_bytes(width: int = 32, height: int = 32) -> bytes:
    buf = io.BytesIO()
    img = Image.new("RGB", (width, height), color=(63, 43, 150))
    img.save(buf, format="PNG")
    return buf.getvalue()


@pytest.mark.integration
async def test_forgot_and_reset_password_lifecycle_and_concurrency(
    client: httpx.AsyncClient,
    fake_email_service: FakeEmailService,
    mongo_db_manager: DatabaseManager,
) -> None:
    auth = await register_and_verify_user(
        client, fake_email_service, username="resetuser", email="reset@example.com"
    )

    # Known and unknown email return identical public responses (no account enumeration)
    unknown_res = await client.post("/forgot-password", json={"email": "nobody@example.com"})
    known_res = await client.post("/forgot-password", json={"email": "reset@example.com"})
    assert unknown_res.status_code == 200
    assert known_res.status_code == 200
    assert unknown_res.json() == known_res.json()

    reset_token = fake_email_service.sent[-1].extract_token()
    assert reset_token is not None

    # Google-only user must NOT receive reset email or gain password login
    await mongo_db_manager.users.insert_one(
        {
            "username": "googleonly_r",
            "email": "gonly_r@example.com",
            "hashed_password": "",
            "google_id": "g-r-1",
            "email_verified": True,
            "token_version": 0,
            "is_active": True,
            "auth_provider": "google",
        }
    )
    sent_before = len(fake_email_service.sent)
    g_forgot = await client.post("/forgot-password", json={"email": "gonly_r@example.com"})
    assert g_forgot.status_code == 200
    assert len(fake_email_service.sent) == sent_before

    # Weak new password rejected without consuming reset token
    weak_res = await client.post("/reset-password", json={"token": reset_token, "new_password": "short"})
    assert weak_res.status_code == 422

    # Concurrent reset attempts with same token: strictly single-use
    r1, r2 = await asyncio.gather(
        client.post(
            "/reset-password",
            json={"token": reset_token, "new_password": "NewStrongPass99"},
        ),
        client.post(
            "/reset-password",
            json={"token": reset_token, "new_password": "NewStrongPass88"},
        ),
    )
    assert sorted([r1.status_code, r2.status_code]) == [200, 400]

    # Existing sessions invalidated immediately after password reset
    assert (await client.get("/users/me", headers=auth["headers"])).status_code == 401
    assert (
        await client.post("/auth/refresh", json={"refresh_token": auth["refresh_token"]})
    ).status_code == 401

    # Expired token fails
    await client.post("/forgot-password", json={"email": "reset@example.com"})
    exp_token = fake_email_service.sent[-1].extract_token()
    assert exp_token
    await mongo_db_manager.auth_tokens.update_one(
        {"token_hash": hash_token(exp_token)},
        {"$set": {"expires_at": utcnow() - timedelta(minutes=1)}},
    )
    assert (
        await client.post(
            "/reset-password",
            json={"token": exp_token, "new_password": "AnotherPass99"},
        )
    ).status_code == 400

    # Email service failure returns 503
    fake_email_service.should_fail = True
    assert (
        await client.post("/forgot-password", json={"email": "reset@example.com"})
    ).status_code == 503


@pytest.mark.integration
async def test_profile_updates_email_change_verification_and_password_change(
    client: httpx.AsyncClient,
    fake_email_service: FakeEmailService,
    mongo_db_manager: DatabaseManager,
) -> None:
    alice = await register_and_verify_user(
        client, fake_email_service, username="alicep", email="alicep@example.com"
    )
    bob = await register_and_verify_user(
        client, fake_email_service, username="bobp", email="bobp@example.com"
    )

    # Update profile fields while omitting others; sending unchanged email works (SettingsPage compatibility)
    up1 = await client.put(
        "/users/update",
        json={
            "full_name": "Alice PlanNex",
            "role": "Lead",
            "department": "Engineering",
            "email": "alicep@example.com",
        },
        headers=alice["headers"],
    )
    assert up1.status_code == 200
    assert up1.json()["full_name"] == "Alice PlanNex"
    assert up1.json()["department"] == "Engineering"

    # Partial update preserves omitted fields and clears explicitly nulled/empty field
    up2 = await client.put(
        "/users/update",
        json={"department": ""},
        headers=alice["headers"],
    )
    assert up2.status_code == 200
    assert up2.json()["full_name"] == "Alice PlanNex"
    assert up2.json()["department"] is None

    # Attempted username change rejected
    bad_user = await client.put("/users/update", json={"username": "newname"}, headers=alice["headers"])
    assert bad_user.status_code == 400

    # Mass assignment extra fields rejected
    mass = await client.put("/users/update", json={"email_verified": True}, headers=alice["headers"])
    assert mass.status_code == 422

    # Duplicate email prevented
    dup_email = await client.put(
        "/users/update",
        json={"email": "bobp@example.com", "old_password": "SecurePass123"},
        headers=alice["headers"],
    )
    assert dup_email.status_code == 409

    # Email change requires current password and verification before taking effect
    no_pw_email = await client.put(
        "/users/update",
        json={"email": "alicep_new@example.com"},
        headers=alice["headers"],
    )
    assert no_pw_email.status_code == 400

    change_email = await client.put(
        "/users/update",
        json={"email": "alicep_new@example.com", "old_password": "SecurePass123"},
        headers=alice["headers"],
    )
    assert change_email.status_code == 200
    assert change_email.json()["email"] == "alicep@example.com"  # Not changed until verified!
    assert change_email.json()["pending_email"] == "alicep_new@example.com"

    email_change_token = fake_email_service.sent[-1].extract_token()
    assert email_change_token
    ver_res = await client.post("/auth/verify-email", json={"token": email_change_token})
    assert ver_res.status_code == 200
    assert ver_res.json()["email"] == "alicep_new@example.com"

    # Failed password validation does not partially update unrelated fields
    bad_pw_update = await client.put(
        "/users/update",
        json={
            "full_name": "Should Not Apply",
            "old_password": "WrongPassword",
            "password": "NewPass123",
        },
        headers=alice["headers"],
    )
    assert bad_pw_update.status_code == 400
    me_after = await client.get("/users/me", headers=alice["headers"])
    assert me_after.json()["full_name"] == "Alice PlanNex"

    # Valid password change invalidates active session
    good_pw_update = await client.put(
        "/users/update",
        json={"old_password": "SecurePass123", "password": "BrandNewPass123"},
        headers=alice["headers"],
    )
    assert good_pw_update.status_code == 200
    assert (await client.get("/users/me", headers=alice["headers"])).status_code == 401

    # Arbitrary external URL in profile_picture_url rejected
    login_new = await client.post("/login", data={"username": "alicep", "password": "BrandNewPass123"})
    new_headers = {"Authorization": f"Bearer {login_new.json()['access_token']}"}
    bad_pic_url = await client.put(
        "/users/update",
        json={"profile_picture_url": "https://evil.example/xss.svg"},
        headers=new_headers,
    )
    assert bad_pic_url.status_code == 400

    # Concurrent pending_email reservations: at most one succeeds (200 vs 409)
    r_al, r_bo = await asyncio.gather(
        client.put(
            "/users/update",
            json={"email": "contested_pending@example.com", "old_password": "BrandNewPass123"},
            headers=new_headers,
        ),
        client.put(
            "/users/update",
            json={"email": "contested_pending@example.com", "old_password": "SecurePass123"},
            headers=bob["headers"],
        ),
    )
    assert sorted([r_al.status_code, r_bo.status_code]) == [200, 409]
    assert (
        await mongo_db_manager.users.count_documents({"pending_email": "contested_pending@example.com"})
        == 1
    )

    # Failed email delivery during email change rolls back pending_email cleanly
    fake_email_service.should_fail = True
    fail_email_change = await client.put(
        "/users/update",
        json={"email": "never_sent@example.com", "old_password": "BrandNewPass123"},
        headers=new_headers,
    )
    fake_email_service.should_fail = False
    assert fail_email_change.status_code == 503
    bob_or_alice = await mongo_db_manager.users.find_one({"username": "alicep"})
    assert bob_or_alice is not None and bob_or_alice.get("pending_email") != "never_sent@example.com"


@pytest.mark.integration
async def test_profile_picture_upload_validation_cleanup_and_security(
    client: httpx.AsyncClient,
    fake_email_service: FakeEmailService,
    test_settings,
    mongo_db_manager: DatabaseManager,
    monkeypatch,
) -> None:
    auth = await register_and_verify_user(
        client, fake_email_service, username="picuser", email="pic@example.com"
    )

    # Reject disguised non-image bytes, SVG, and oversized payloads
    bad_bytes = await client.post(
        "/users/profile-picture",
        files={"file": ("avatar.jpg", b"#!/bin/sh\nrm -rf /", "image/jpeg")},
        headers=auth["headers"],
    )
    assert bad_bytes.status_code == 400

    svg_res = await client.post(
        "/users/profile-picture",
        files={"file": ("avatar.svg", b"<svg onload='alert(1)'></svg>", "image/svg+xml")},
        headers=auth["headers"],
    )
    assert svg_res.status_code == 400

    big_payload = b"0" * (test_settings.max_upload_size_bytes + 1024)
    big_res = await client.post(
        "/users/profile-picture",
        files={"file": ("big.png", big_payload, "image/png")},
        headers=auth["headers"],
    )
    assert big_res.status_code == 413

    # Upload valid PNG
    png1 = _make_png_bytes(40, 40)
    up1 = await client.post(
        "/users/profile-picture",
        files={"file": ("../../etc/passwd.png", png1, "image/png")},
        headers=auth["headers"],
    )
    assert up1.status_code == 200
    url1 = up1.json()["profile_picture_url"]
    filename1 = url1.rsplit("/", 1)[-1]
    assert "passwd" not in filename1
    assert (test_settings.upload_dir / filename1).is_file()

    # Uploaded image is served safely with nosniff header
    served = await client.get(f"/uploads/{filename1}")
    assert served.status_code == 200
    assert served.headers["x-content-type-options"] == "nosniff"

    # Path traversal rejected
    assert (await client.get("/uploads/..%2F..%2Fetc%2Fpasswd")).status_code in (400, 404)

    # Replacing avatar cleans up old image file
    png2 = _make_png_bytes(48, 48)
    up2 = await client.post(
        "/users/profile-picture",
        files={"file": ("new.png", png2, "image/png")},
        headers=auth["headers"],
    )
    assert up2.status_code == 200
    filename2 = up2.json()["profile_picture_url"].rsplit("/", 1)[-1]
    assert (test_settings.upload_dir / filename2).is_file()
    assert not (test_settings.upload_dir / filename1).exists()

    # Simulated DB failure cleans up newly written upload file
    async def failing_find_one_and_update(*args, **kwargs):
        raise PyMongoError("simulated failure")

    monkeypatch.setattr(mongo_db_manager.users, "find_one_and_update", failing_find_one_and_update)
    files_before = set(p.name for p in test_settings.upload_dir.iterdir())
    fail_up = await client.post(
        "/users/profile-picture",
        files={"file": ("fail.png", png2, "image/png")},
        headers=auth["headers"],
    )
    assert fail_up.status_code == 503
    files_after = set(p.name for p in test_settings.upload_dir.iterdir())
    assert files_before == files_after
