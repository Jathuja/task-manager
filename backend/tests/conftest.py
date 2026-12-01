from __future__ import annotations

import os
import re
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, AsyncIterator, Optional

import httpx
import pytest
from fastapi import FastAPI
from pymongo import AsyncMongoClient
from starlette.testclient import TestClient

# Force testing environment before importing backend modules
os.environ["APP_ENV"] = "testing"

from core.config import Settings
from core.database import DatabaseManager
from core.exceptions import ServiceUnavailableError
from main import create_app
from services.storage_service import ProfileStorageService


@dataclass
class CapturedEmail:
    to_email: str
    subject: str
    text_body: str
    html_body: str

    def extract_token(self) -> Optional[str]:
        match = re.search(r"token=([A-Za-z0-9_-]+)", self.text_body)
        return match.group(1) if match else None


@dataclass
class FakeEmailService:
    is_configured: bool = True
    should_fail: bool = False
    sent: list[CapturedEmail] = field(default_factory=list)

    async def send_email(
        self,
        *,
        to_email: str,
        subject: str,
        text_body: str,
        html_body: str,
    ) -> None:
        if not self.is_configured:
            raise ServiceUnavailableError("Email delivery is disabled.")
        if self.should_fail:
            raise ServiceUnavailableError("Simulated SMTP failure.")
        self.sent.append(
            CapturedEmail(
                to_email=to_email,
                subject=subject,
                text_body=text_body,
                html_body=html_body,
            )
        )

    async def send_verification_email(
        self, *, to_email: str, username: str, verify_link: str, expires_hours: int
    ) -> None:
        await self.send_email(
            to_email=to_email,
            subject="Verify your PlanNex email address",
            text_body=f"Hi {username}, verify: {verify_link} ({expires_hours}h)",
            html_body=f"<a href='{verify_link}'>Verify</a>",
        )

    async def send_password_reset_email(
        self, *, to_email: str, username: str, reset_link: str, expires_minutes: int
    ) -> None:
        await self.send_email(
            to_email=to_email,
            subject="Reset your PlanNex password",
            text_body=f"Hi {username}, reset: {reset_link} ({expires_minutes}m)",
            html_body=f"<a href='{reset_link}'>Reset</a>",
        )


def make_test_settings(
    *,
    db_name: str,
    upload_dir: Path,
    mongo_url: Optional[str] = None,
    **overrides: Any,
) -> Settings:
    url = mongo_url or os.getenv("TEST_MONGODB_URL", "mongodb://127.0.0.1:27017")
    params: dict[str, Any] = {
        "_env_file": None,
        "app_env": "testing",
        "database_url": url,
        "database_name": db_name,
        "jwt_secret_key": "test-only-super-long-random-secret-key-0123456789abcdef",
        "access_token_expire_minutes": 30,
        "refresh_token_expire_days": 7,
        "frontend_url": "http://localhost:3000",
        "public_base_url": "http://127.0.0.1:8000",
        "cors_allowed_origins": ["http://localhost:3000", "http://127.0.0.1:3000"],
        "google_oauth_enabled": True,
        "google_client_id": "test-google-client-id-12345.apps.googleusercontent.com",
        "google_client_secret": "test-google-client-secret-abcdef",
        "google_mobile_client_ids": ["test-mobile-client-id.apps.googleusercontent.com"],
        "email_enabled": True,
        "smtp_host": "127.0.0.1",
        "smtp_port": 1025,
        "upload_dir": upload_dir,
        "alert_scheduler_enabled": False,
        "rate_limit_enabled": False,
        "deadline_timezone": "UTC",
    }
    params.update(overrides)
    return Settings(**params)


@pytest.fixture
def test_settings(tmp_path: Path) -> Settings:
    db_name = f"plannex_test_{uuid.uuid4().hex[:12]}"
    return make_test_settings(db_name=db_name, upload_dir=tmp_path / "uploads")


@pytest.fixture
async def mongo_db_manager(test_settings: Settings) -> AsyncIterator[DatabaseManager]:
    client = AsyncMongoClient(
        test_settings.database_url,
        serverSelectionTimeoutMS=2500,
        connectTimeoutMS=2500,
        tz_aware=True,
    )
    db_mgr = DatabaseManager(test_settings, client=client)
    try:
        ok = await db_mgr.ping()
        if not ok:
            pytest.skip("Local MongoDB instance is not available for integration tests.")
    except Exception:
        await client.close()
        pytest.skip("Local MongoDB instance is not available for integration tests.")

    await db_mgr.ensure_indexes()
    try:
        yield db_mgr
    finally:
        await client.drop_database(test_settings.database_name)
        await client.close()


@pytest.fixture
def fake_email_service() -> FakeEmailService:
    return FakeEmailService()


@pytest.fixture
def app_instance(
    test_settings: Settings,
    mongo_db_manager: DatabaseManager,
    fake_email_service: FakeEmailService,
) -> FastAPI:
    storage = ProfileStorageService(test_settings)
    app = create_app(
        settings=test_settings,
        db_manager=mongo_db_manager,
        email_service=fake_email_service,
        storage_service=storage,
    )
    return app


@pytest.fixture
async def client(app_instance: FastAPI) -> AsyncIterator[httpx.AsyncClient]:
    transport = httpx.ASGITransport(app=app_instance)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as async_client:
        yield async_client


@pytest.fixture
def sync_client(test_settings: Settings, fake_email_service: FakeEmailService) -> TestClient:
    """Starlette TestClient running full FastAPI lifespan (ideal for WebSocket tests)."""
    client = AsyncMongoClient(
        test_settings.database_url,
        serverSelectionTimeoutMS=2500,
        connectTimeoutMS=2500,
        tz_aware=True,
    )
    db_mgr = DatabaseManager(test_settings, client=client)
    storage = ProfileStorageService(test_settings)
    app = create_app(
        settings=test_settings,
        db_manager=db_mgr,
        email_service=fake_email_service,
        storage_service=storage,
    )
    with TestClient(app) as tc:
        yield tc
    import asyncio

    async def _cleanup() -> None:
        c = AsyncMongoClient(test_settings.database_url, serverSelectionTimeoutMS=2500)
        await c.drop_database(test_settings.database_name)
        await c.close()

    asyncio.run(_cleanup())


async def register_and_verify_user(
    client: httpx.AsyncClient,
    fake_email: FakeEmailService,
    *,
    username: str = "alice",
    email: str = "alice@example.com",
    password: str = "SecurePass123",
) -> dict[str, Any]:
    reg_res = await client.post(
        "/register",
        json={"username": username, "email": email, "password": password},
    )
    assert reg_res.status_code == 201, reg_res.text
    token = fake_email.sent[-1].extract_token()
    assert token is not None
    ver_res = await client.post("/auth/verify-email", json={"token": token})
    assert ver_res.status_code == 200, ver_res.text
    login_res = await client.post(
        "/login",
        data={"username": username, "password": password},
    )
    assert login_res.status_code == 200, login_res.text
    tokens = login_res.json()
    return {
        "user": reg_res.json(),
        "access_token": tokens["access_token"],
        "refresh_token": tokens["refresh_token"],
        "headers": {"Authorization": f"Bearer {tokens['access_token']}"},
    }
