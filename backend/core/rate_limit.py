from __future__ import annotations

import asyncio
import hashlib
import math
import time
from collections import deque
from datetime import datetime, timezone
from typing import Callable, Optional

from fastapi import Depends, Request
from pymongo import ReturnDocument

from core.config import Settings
from core.database import DatabaseManager, get_db_manager
from core.exceptions import RateLimitError
from core.security import get_app_settings


def get_client_ip(request: Request, settings: Settings) -> str:
    """Resolve client IP safely, honoring proxy headers only when configured."""
    if settings.trust_proxy_headers:
        xff = request.headers.get("X-Forwarded-For")
        if xff:
            first_hop = xff.split(",")[0].strip()
            if first_hop:
                return first_hop
        x_real_ip = request.headers.get("X-Real-IP")
        if x_real_ip and x_real_ip.strip():
            return x_real_ip.strip()
    if request.client and request.client.host:
        return request.client.host
    return "unknown"


class InMemoryRateLimiter:
    """Async sliding-window rate limiter for single-process deployments and tests."""

    def __init__(self) -> None:
        self._buckets: dict[str, deque[float]] = {}
        self._lock = asyncio.Lock()

    async def check(self, key: str, max_requests: int, window_seconds: int) -> tuple[bool, int]:
        now = time.monotonic()
        cutoff = now - window_seconds
        async with self._lock:
            dq = self._buckets.setdefault(key, deque())
            while dq and dq[0] <= cutoff:
                dq.popleft()
            if len(dq) >= max_requests:
                retry_after = max(1, int(math.ceil(dq[0] + window_seconds - now)))
                return False, retry_after
            dq.append(now)
            return True, 0

    def reset(self) -> None:
        self._buckets.clear()


class MongoRateLimiter:
    """Fixed-window atomic rate limiter backed by MongoDB for multi-worker consistency."""

    async def check(
        self, db: DatabaseManager, key: str, max_requests: int, window_seconds: int
    ) -> tuple[bool, int]:
        now_ts = int(time.time())
        window_id = now_ts // window_seconds
        window_end_ts = (window_id + 1) * window_seconds
        retry_after = max(1, window_end_ts - now_ts)
        bucket_key = f"{key}:{window_id}"
        expires_at = datetime.fromtimestamp(window_end_ts + 5, tz=timezone.utc)

        doc = await db.rate_limits.find_one_and_update(
            {"key": bucket_key},
            {
                "$inc": {"count": 1},
                "$setOnInsert": {"expires_at": expires_at},
            },
            upsert=True,
            return_document=ReturnDocument.AFTER,
        )
        if doc and int(doc.get("count", 0)) > max_requests:
            return False, retry_after
        return True, 0


def _default_key_suffix(request: Request, settings: Settings) -> str:
    return get_client_ip(request, settings)


def rate_limit(
    scope: str,
    max_requests: int,
    window_seconds: int,
    key_fn: Optional[Callable[[Request, Settings], str]] = None,
):
    """Create a FastAPI dependency enforcing per-endpoint rate limiting."""

    async def _dependency(
        request: Request,
        settings: Settings = Depends(get_app_settings),
        db: DatabaseManager = Depends(get_db_manager),
    ) -> None:
        if not settings.rate_limit_enabled:
            return

        suffix = key_fn(request, settings) if key_fn else _default_key_suffix(request, settings)
        key_digest = hashlib.sha256(f"{scope}:{suffix}".encode("utf-8")).hexdigest()[:32]
        limiter_key = f"{scope}:{key_digest}"

        if settings.rate_limit_backend == "mongodb":
            mongo_limiter = MongoRateLimiter()
            allowed, retry_after = await mongo_limiter.check(
                db=db,
                key=limiter_key,
                max_requests=max_requests,
                window_seconds=window_seconds,
            )
        else:
            mem_limiter: Optional[InMemoryRateLimiter] = getattr(request.app.state, "rate_limiter", None)
            if mem_limiter is None:
                mem_limiter = InMemoryRateLimiter()
                request.app.state.rate_limiter = mem_limiter
            allowed, retry_after = await mem_limiter.check(
                key=limiter_key,
                max_requests=max_requests,
                window_seconds=window_seconds,
            )

        if not allowed:
            raise RateLimitError(retry_after=retry_after)

    return _dependency
