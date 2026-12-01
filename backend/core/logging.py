from __future__ import annotations

import contextvars
import logging
import re
import uuid
from typing import Callable

from fastapi import Request, Response
from starlette.middleware.base import BaseHTTPMiddleware

request_id_ctx: contextvars.ContextVar[str] = contextvars.ContextVar("request_id", default="-")

_SENSITIVE_QUERY_RE = re.compile(
    r"((?:token|access_token|refresh_token|code|ticket|password|secret)=)([^&\s]+)",
    re.IGNORECASE,
)
_BEARER_RE = re.compile(r"(Bearer\s+)[A-Za-z0-9\-._~+/]+=*", re.IGNORECASE)
_VALID_REQUEST_ID_RE = re.compile(r"^[A-Za-z0-9._-]{1,64}$")


class RedactingFilter(logging.Filter):
    """Attach correlation ID and scrub credential/token patterns from log messages."""

    def filter(self, record: logging.LogRecord) -> bool:
        record.request_id = request_id_ctx.get()
        if isinstance(record.msg, str):
            msg = _SENSITIVE_QUERY_RE.sub(r"\1[REDACTED]", record.msg)
            msg = _BEARER_RE.sub(r"\1[REDACTED]", msg)
            record.msg = msg
        return True


def configure_logging(level: str = "INFO") -> None:
    """Configure root/application logging cleanly without duplicate handlers."""
    root = logging.getLogger()
    root.setLevel(getattr(logging, level.upper(), logging.INFO))

    if not root.handlers:
        handler = logging.StreamHandler()
        formatter = logging.Formatter(
            fmt="%(asctime)s %(levelname)s [%(name)s] [req=%(request_id)s] %(message)s",
            datefmt="%Y-%m-%dT%H:%M:%SZ",
        )
        handler.setFormatter(formatter)
        handler.addFilter(RedactingFilter())
        root.addHandler(handler)
    else:
        for handler in root.handlers:
            if not any(isinstance(f, RedactingFilter) for f in handler.filters):
                handler.addFilter(RedactingFilter())

    # Silence overly chatty third-party debug loggers while retaining warnings/errors
    logging.getLogger("pymongo").setLevel(logging.WARNING)
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)


class RequestCorrelationMiddleware(BaseHTTPMiddleware):
    """Assign and propagate a safe X-Request-ID correlation header per HTTP request."""

    async def dispatch(self, request: Request, call_next: Callable) -> Response:
        incoming = request.headers.get("X-Request-ID", "").strip()
        req_id = incoming if _VALID_REQUEST_ID_RE.match(incoming) else uuid.uuid4().hex[:16]
        token = request_id_ctx.set(req_id)
        try:
            response = await call_next(request)
            response.headers["X-Request-ID"] = req_id
            return response
        finally:
            request_id_ctx.reset(token)
