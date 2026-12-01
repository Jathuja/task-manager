from __future__ import annotations

import io
import logging
import os
import re
import uuid
from pathlib import Path
from typing import Optional
from urllib.parse import urlparse

import anyio
from fastapi import HTTPException, UploadFile, status
from PIL import Image, ImageOps, UnidentifiedImageError

from core.config import Settings

logger = logging.getLogger(__name__)

ALLOWED_IMAGE_FORMATS = {
    "JPEG": ("jpg", "image/jpeg"),
    "PNG": ("png", "image/png"),
    "WEBP": ("webp", "image/webp"),
}

SAFE_UPLOAD_FILENAME_RE = re.compile(r"^[A-Za-z0-9_-]{8,64}\.(jpg|jpeg|png|webp)$")
CHUNK_SIZE = 65536


def _process_and_sanitize_image(raw_bytes: bytes, settings: Settings) -> tuple[bytes, str]:
    """Validate actual image bytes with Pillow and re-encode cleanly without EXIF/payloads."""
    Image.MAX_IMAGE_PIXELS = settings.max_image_pixels
    try:
        with Image.open(io.BytesIO(raw_bytes)) as img:
            img.verify()
    except Image.DecompressionBombError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Image dimensions exceed maximum allowed pixel limit.",
        ) from exc
    except (UnidentifiedImageError, OSError, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid or corrupted image file. Only JPEG, PNG, and WEBP images are supported.",
        ) from exc

    try:
        with Image.open(io.BytesIO(raw_bytes)) as img:
            fmt = (img.format or "").upper()
            if fmt not in ALLOWED_IMAGE_FORMATS:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Unsupported image format. Allowed formats: JPEG, PNG, WEBP.",
                )
            width, height = img.size
            if (
                width <= 0
                or height <= 0
                or width > settings.max_image_width
                or height > settings.max_image_height
                or width * height > settings.max_image_pixels
            ):
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=(
                        f"Image dimensions must not exceed "
                        f"{settings.max_image_width}x{settings.max_image_height}."
                    ),
                )

            ext, _mime = ALLOWED_IMAGE_FORMATS[fmt]
            # Normalize orientation and re-encode to strip metadata / trailing payloads
            normalized = ImageOps.exif_transpose(img)
            out_buf = io.BytesIO()
            if fmt == "JPEG":
                if normalized.mode not in ("RGB", "L"):
                    normalized = normalized.convert("RGB")
                normalized.save(out_buf, format="JPEG", quality=90, optimize=True)
            elif fmt == "PNG":
                if normalized.mode not in ("RGB", "RGBA", "L", "LA"):
                    normalized = normalized.convert("RGBA")
                normalized.save(out_buf, format="PNG", optimize=True)
            else:
                if normalized.mode not in ("RGB", "RGBA"):
                    normalized = normalized.convert("RGBA")
                normalized.save(out_buf, format="WEBP", quality=90)

            return out_buf.getvalue(), ext
    except HTTPException:
        raise
    except Image.DecompressionBombError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Image dimensions exceed maximum allowed pixel limit.",
        ) from exc
    except Exception as exc:
        logger.warning("Failed processing uploaded image: %s", type(exc).__name__)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Could not process uploaded image.",
        ) from exc


def _write_atomic(upload_dir: Path, filename: str, data: bytes) -> Path:
    upload_dir.mkdir(parents=True, exist_ok=True)
    target = (upload_dir / filename).resolve()
    if target.parent != upload_dir.resolve():
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid upload path.")

    tmp_path = upload_dir / f".tmp_{uuid.uuid4().hex}"
    try:
        with open(tmp_path, "wb") as f:
            f.write(data)
        os.replace(tmp_path, target)
    except Exception:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
        raise
    return target


def _delete_file_sync(path: Path) -> None:
    try:
        path.unlink(missing_ok=True)
    except OSError as exc:
        logger.warning("Failed deleting upload file %s: %s", path.name, type(exc).__name__)


class ProfileStorageService:
    """Securely validates, stores, serves, and cleans up profile pictures."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.upload_dir = settings.upload_dir.resolve()

    async def save_profile_picture(self, file: UploadFile) -> tuple[str, str]:
        """Stream upload up to max size, validate image content, and store safely."""
        chunks: list[bytes] = []
        total_read = 0
        max_bytes = self.settings.max_upload_size_bytes

        try:
            while True:
                chunk = await file.read(CHUNK_SIZE)
                if not chunk:
                    break
                total_read += len(chunk)
                if total_read > max_bytes:
                    raise HTTPException(
                        status_code=status.HTTP_413_CONTENT_TOO_LARGE,
                        detail=f"File size exceeds maximum allowed limit of {max_bytes // (1024 * 1024)} MB.",
                    )
                chunks.append(chunk)
        finally:
            await file.close()

        if total_read == 0:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Uploaded file is empty.",
            )

        raw_bytes = b"".join(chunks)
        sanitized_bytes, ext = await anyio.to_thread.run_sync(
            _process_and_sanitize_image, raw_bytes, self.settings
        )
        filename = f"{uuid.uuid4().hex}.{ext}"

        try:
            await anyio.to_thread.run_sync(_write_atomic, self.upload_dir, filename, sanitized_bytes)
        except HTTPException:
            raise
        except OSError as exc:
            logger.error("Failed storing profile picture: %s", type(exc).__name__)
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Failed to store profile picture.",
            ) from exc

        public_url = f"{self.settings.public_base_url}/uploads/{filename}"
        return filename, public_url

    def extract_managed_filename(self, url: Optional[str]) -> Optional[str]:
        """Return safe filename if url points to this backend's managed uploads directory."""
        if not url:
            return None
        parsed = urlparse(url.strip())
        path = parsed.path if parsed.scheme or parsed.netloc else url.strip()
        if not path.startswith("/uploads/"):
            return None
        candidate = path[len("/uploads/") :]
        if "/" in candidate or "\\" in candidate or ".." in candidate:
            return None
        if not SAFE_UPLOAD_FILENAME_RE.match(candidate):
            return None
        if parsed.netloc:
            expected_netloc = urlparse(self.settings.public_base_url).netloc
            if parsed.netloc != expected_netloc and parsed.netloc not in {
                "127.0.0.1:8000",
                "localhost:8000",
            }:
                return None
        return candidate

    def resolve_upload_path(self, filename: str) -> Path:
        if not SAFE_UPLOAD_FILENAME_RE.match(filename):
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid filename.")
        resolved = (self.upload_dir / filename).resolve()
        if resolved.parent != self.upload_dir:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid file path.")
        return resolved

    async def delete_managed_file(self, filename: Optional[str]) -> None:
        if not filename:
            return
        if not SAFE_UPLOAD_FILENAME_RE.match(filename):
            return
        resolved = (self.upload_dir / filename).resolve()
        if resolved.parent == self.upload_dir:
            await anyio.to_thread.run_sync(_delete_file_sync, resolved)
