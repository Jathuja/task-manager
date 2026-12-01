from __future__ import annotations

import io
from pathlib import Path
from unittest.mock import AsyncMock

import pytest
from fastapi import HTTPException, UploadFile
from PIL import Image

from core.config import Settings
from core.exceptions import ServiceUnavailableError
from services.email_service import SmtpEmailService
from services.storage_service import ProfileStorageService


@pytest.mark.unit
async def test_smtp_email_service_escaping_disabled_and_failure(tmp_path: Path, monkeypatch) -> None:
    disabled_settings = Settings(
        _env_file=None, app_env="testing", email_enabled=False, upload_dir=tmp_path
    )
    disabled_svc = SmtpEmailService(disabled_settings)
    assert disabled_svc.is_configured is False
    with pytest.raises(ServiceUnavailableError):
        await disabled_svc.send_verification_email(
            to_email="u@example.com",
            username="u",
            verify_link="http://localhost:3000/verify-email?token=abc",
            expires_hours=24,
        )

    enabled_settings = Settings(
        _env_file=None,
        app_env="testing",
        email_enabled=True,
        smtp_host="mailpit",
        smtp_port=1025,
        upload_dir=tmp_path,
    )
    svc = SmtpEmailService(enabled_settings)
    send_mock = AsyncMock(return_value=({}, "250 Ok"))
    monkeypatch.setattr("services.email_service.aiosmtplib.send", send_mock)

    await svc.send_verification_email(
        to_email="u@example.com",
        username="<script>alert(1)</script>",
        verify_link="http://localhost:3000/verify-email?token=abc",
        expires_hours=24,
    )
    await svc.send_password_reset_email(
        to_email="u@example.com",
        username="alice",
        reset_link="http://localhost:3000/reset-password?token=xyz",
        expires_minutes=15,
    )
    assert send_mock.await_count == 2
    sent_msg = send_mock.await_args_list[0].args[0]
    html_part = sent_msg.get_body(preferencelist=("html",)).get_content()
    assert "&lt;script&gt;" in html_part

    monkeypatch.setattr(
        "services.email_service.aiosmtplib.send",
        AsyncMock(side_effect=OSError("connection refused")),
    )
    with pytest.raises(ServiceUnavailableError):
        await svc.send_password_reset_email(
            to_email="u@example.com",
            username="alice",
            reset_link="http://localhost:3000/reset-password?token=xyz",
            expires_minutes=15,
        )


@pytest.mark.unit
async def test_storage_service_jpeg_webp_empty_and_dimension_limits(tmp_path: Path) -> None:
    settings = Settings(
        _env_file=None,
        app_env="testing",
        upload_dir=tmp_path / "uploads",
        max_image_width=100,
        max_image_height=100,
        max_image_pixels=10000,
    )
    storage = ProfileStorageService(settings)

    # Empty upload rejected
    empty_upload = UploadFile(filename="empty.jpg", file=io.BytesIO(b""))
    with pytest.raises(HTTPException) as exc_empty:
        await storage.save_profile_picture(empty_upload)
    assert exc_empty.value.status_code == 400

    # Oversized dimensions rejected
    big_buf = io.BytesIO()
    Image.new("RGB", (150, 150), color=(0, 0, 0)).save(big_buf, format="PNG")
    big_buf.seek(0)
    with pytest.raises(HTTPException) as exc_dim:
        await storage.save_profile_picture(UploadFile(filename="big.png", file=big_buf))
    assert exc_dim.value.status_code == 400

    # Valid JPEG and WEBP accepted and re-encoded
    jpg_buf = io.BytesIO()
    Image.new("RGB", (30, 30), color=(10, 20, 30)).save(jpg_buf, format="JPEG")
    jpg_buf.seek(0)
    jpg_name, _ = await storage.save_profile_picture(UploadFile(filename="a.jpeg", file=jpg_buf))
    assert jpg_name.endswith(".jpg")

    webp_buf = io.BytesIO()
    Image.new("RGBA", (30, 30), color=(10, 20, 30, 255)).save(webp_buf, format="WEBP")
    webp_buf.seek(0)
    webp_name, _ = await storage.save_profile_picture(UploadFile(filename="a.webp", file=webp_buf))
    assert webp_name.endswith(".webp")
