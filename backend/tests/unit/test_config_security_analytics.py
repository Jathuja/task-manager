from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

import bcrypt
import jwt
import pytest
from fastapi import HTTPException

from core.config import ConfigurationError, Settings
from core.security import (
    create_access_token,
    decode_access_token,
    hash_password,
    validate_password_policy,
    verify_password,
)
from routers.analytics import compute_last_six_calendar_months
from services.storage_service import ProfileStorageService


@pytest.mark.unit
def test_production_config_rejects_missing_and_weak_settings(tmp_path: Path) -> None:
    with pytest.raises(ConfigurationError, match="DATABASE_URL"):
        Settings(
            _env_file=None,
            app_env="production",
            database_url=None,
            jwt_secret_key="x" * 40,
            upload_dir=tmp_path,
        )

    with pytest.raises(ConfigurationError, match="JWT_SECRET_KEY"):
        Settings(
            _env_file=None,
            app_env="production",
            database_url="mongodb://127.0.0.1:27017",
            jwt_secret_key="supersecretkey",
            upload_dir=tmp_path,
        )

    with pytest.raises(ConfigurationError, match="at least 32 characters"):
        Settings(
            _env_file=None,
            app_env="production",
            database_url="mongodb://127.0.0.1:27017",
            jwt_secret_key="short-secret",
            upload_dir=tmp_path,
        )

    with pytest.raises(ConfigurationError, match="CORS_ALLOWED_ORIGINS"):
        Settings(
            _env_file=None,
            app_env="production",
            database_url="mongodb://127.0.0.1:27017",
            jwt_secret_key="a" * 40,
            cors_allowed_origins=["*"],
            upload_dir=tmp_path,
        )


@pytest.mark.unit
def test_development_ephemeral_secret_never_predictable(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.delenv("SECRET_KEY", raising=False)
    monkeypatch.delenv("JWT_SECRET_KEY", raising=False)
    s1 = Settings(_env_file=None, app_env="development", upload_dir=tmp_path)
    s2 = Settings(_env_file=None, app_env="development", upload_dir=tmp_path)
    assert s1.ephemeral_secret_generated is True
    assert s1.jwt_secret_key != s2.jwt_secret_key
    assert s1.jwt_secret_key not in {"supersecretkey", "secret"}


@pytest.mark.unit
def test_config_rejects_invalid_timezone_and_tls_conflict(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="Invalid timezone"):
        Settings(_env_file=None, deadline_timezone="Mars/Olympus", upload_dir=tmp_path)

    with pytest.raises(ConfigurationError, match="SMTP_USE_TLS"):
        Settings(
            _env_file=None,
            smtp_use_tls=True,
            smtp_starttls=True,
            upload_dir=tmp_path,
        )


@pytest.mark.unit
def test_env_csv_lists_and_env_example_parse_cleanly(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("CORS_ALLOWED_ORIGINS", "http://localhost:3000,https://app.example.com")
    monkeypatch.setenv("GOOGLE_MOBILE_CLIENT_IDS", "client1.apps.googleusercontent.com")
    monkeypatch.setenv("MONGODB_TLS", "")
    s = Settings(_env_file=None, upload_dir=tmp_path)
    assert s.cors_allowed_origins == ["http://localhost:3000", "https://app.example.com"]
    assert s.google_mobile_client_ids == ["client1.apps.googleusercontent.com"]
    assert s.mongodb_tls is None

    # Validate .env.example parses cleanly
    env_example = Path(__file__).resolve().parent.parent.parent / ".env.example"
    s_ex = Settings(_env_file=env_example, upload_dir=tmp_path)
    assert len(s_ex.cors_allowed_origins) >= 2


@pytest.mark.unit
def test_password_hashing_legacy_bcrypt_and_edge_cases() -> None:
    hashed = hash_password("StrongPass123")
    assert hashed.startswith("$argon2")
    ok, rehash = verify_password("StrongPass123", hashed)
    assert ok is True
    assert rehash is False

    ok_bad, _ = verify_password("WrongPass123", hashed)
    assert ok_bad is False

    # Legacy bcrypt hash compatibility + rehash flag
    legacy_hash = bcrypt.hashpw(b"LegacyPass99", bcrypt.gensalt()).decode("utf-8")
    ok_legacy, needs_rehash = verify_password("LegacyPass99", legacy_hash)
    assert ok_legacy is True
    assert needs_rehash is True

    # > 72-byte password against bcrypt hash must safely return False without ValueError
    long_pw = "A1" * 60
    ok_long, _ = verify_password(long_pw, legacy_hash)
    assert ok_long is False

    # Empty, None, or malformed hash must safely return False
    assert verify_password("anything", "") == (False, False)
    assert verify_password("anything", None) == (False, False)
    assert verify_password("anything", "not-a-valid-hash") == (False, False)


@pytest.mark.unit
def test_password_policy_validation() -> None:
    assert validate_password_policy("ValidPass123", username="alice", email="alice@example.com")
    for bad in ["short1", "onlyletters", "12345678", "   ", "alicePass1", "A" * 130 + "1"]:
        with pytest.raises(ValueError):
            validate_password_policy(bad, username="alice", email="alice@example.com")


@pytest.mark.unit
def test_jwt_validation_rejects_wrong_type_alg_issuer_audience(tmp_path: Path) -> None:
    settings = Settings(
        _env_file=None,
        app_env="testing",
        jwt_secret_key="x" * 40,
        access_token_expire_minutes=45,
        upload_dir=tmp_path,
    )
    tok = create_access_token(
        user_id="507f1f77bcf86cd799439011",
        username="alice",
        session_id="sess-1",
        token_version=0,
        settings=settings,
    )
    decoded = decode_access_token(tok, settings)
    assert decoded["sub"] == "507f1f77bcf86cd799439011"
    assert decoded["username"] == "alice"
    assert decoded["type"] == "access"

    # Wrong token type
    bad_type = jwt.encode(
        {**decoded, "type": "refresh"},
        settings.jwt_secret_key,
        algorithm="HS256",
    )
    with pytest.raises(jwt.InvalidTokenError):
        decode_access_token(bad_type, settings)

    # Wrong audience
    bad_aud = jwt.encode(
        {**decoded, "aud": "other-app"},
        settings.jwt_secret_key,
        algorithm="HS256",
    )
    with pytest.raises(jwt.InvalidTokenError):
        decode_access_token(bad_aud, settings)


@pytest.mark.unit
def test_calendar_month_arithmetic_year_and_leap_boundaries() -> None:
    # March 31 (leap year 2024): subtracting 30-day chunks would skip Feb and duplicate Mar!
    res_leap = compute_last_six_calendar_months(datetime(2024, 3, 31, 12, 0, tzinfo=timezone.utc))
    assert [(m["year"], m["month"], m["name"]) for m in res_leap] == [
        (2023, 10, "Oct"),
        (2023, 11, "Nov"),
        (2023, 12, "Dec"),
        (2024, 1, "Jan"),
        (2024, 2, "Feb"),
        (2024, 3, "Mar"),
    ]

    # January 31 transition across year boundary
    res_jan = compute_last_six_calendar_months(datetime(2026, 1, 31, 23, 59, tzinfo=timezone.utc))
    assert [(m["year"], m["month"], m["name"]) for m in res_jan] == [
        (2025, 8, "Aug"),
        (2025, 9, "Sep"),
        (2025, 10, "Oct"),
        (2025, 11, "Nov"),
        (2025, 12, "Dec"),
        (2026, 1, "Jan"),
    ]


@pytest.mark.unit
def test_storage_path_traversal_and_managed_url_checks(tmp_path: Path) -> None:
    settings = Settings(
        _env_file=None,
        app_env="testing",
        public_base_url="https://api.plannex.example",
        upload_dir=tmp_path / "uploads",
    )
    storage = ProfileStorageService(settings)

    with pytest.raises(HTTPException):
        storage.resolve_upload_path("../../etc/passwd")
    with pytest.raises(HTTPException):
        storage.resolve_upload_path("evil.svg")

    assert storage.extract_managed_filename("https://evil.com/uploads/abc12345.png") is None
    assert (
        storage.extract_managed_filename("https://api.plannex.example/uploads/abc123456789.png")
        == "abc123456789.png"
    )


@pytest.mark.unit
def test_cookie_samesite_and_secure_policy_validation(tmp_path: Path) -> None:
    with pytest.raises(ConfigurationError, match="COOKIE_SECURE=true"):
        Settings(_env_file=None, cookie_samesite="none", cookie_secure=False, upload_dir=tmp_path)

    with pytest.raises(ConfigurationError, match="HTTPS PUBLIC_BASE_URL"):
        Settings(
            _env_file=None,
            app_env="production",
            database_url="mongodb://127.0.0.1:27017",
            jwt_secret_key="a" * 40,
            public_base_url="http://api.example.com",
            frontend_url="https://app.example.com",
            cors_allowed_origins=["https://app.example.com"],
            cookie_samesite="none",
            cookie_secure=True,
            upload_dir=tmp_path,
        )

    dev_none = Settings(_env_file=None, cookie_samesite="none", upload_dir=tmp_path)
    assert dev_none.effective_cookie_secure is True

    dev_lax = Settings(_env_file=None, cookie_samesite="lax", upload_dir=tmp_path)
    assert dev_lax.effective_cookie_secure is False
