from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from typing import Any, Optional, TypeVar

import certifi
from fastapi import Request
from pymongo import ASCENDING, DESCENDING, AsyncMongoClient
from pymongo.asynchronous.client_session import AsyncClientSession
from pymongo.asynchronous.collection import AsyncCollection
from pymongo.asynchronous.database import AsyncDatabase
from pymongo.errors import OperationFailure, PyMongoError

from core.config import ConfigurationError, Settings

logger = logging.getLogger(__name__)

T = TypeVar("T")


def _should_use_tls(settings: Settings) -> bool:
    if settings.mongodb_tls is not None:
        return settings.mongodb_tls
    url = (settings.database_url or "").lower()
    return url.startswith("mongodb+srv://") or "tls=true" in url or "ssl=true" in url


class DatabaseManager:
    """Manages lifecycle, collections, indexes, and transactions for PyMongo AsyncMongoClient."""

    def __init__(
        self,
        settings: Settings,
        client: Optional[AsyncMongoClient] = None,
    ) -> None:
        self.settings = settings
        self._client: Optional[AsyncMongoClient] = client
        self._owns_client: bool = client is None
        self._is_replica_set: Optional[bool] = None
        self._collections: dict[str, AsyncCollection] = {}

    def connect(self) -> None:
        if self._client is not None:
            return
        if not self.settings.database_url:
            raise ConfigurationError("DATABASE_URL is not configured.")

        kwargs: dict[str, Any] = {
            "connectTimeoutMS": self.settings.mongodb_connect_timeout_ms,
            "serverSelectionTimeoutMS": self.settings.mongodb_server_selection_timeout_ms,
            "maxPoolSize": self.settings.mongodb_max_pool_size,
            "minPoolSize": self.settings.mongodb_min_pool_size,
            "tz_aware": True,
        }
        if _should_use_tls(self.settings):
            kwargs["tls"] = True
            kwargs["tlsCAFile"] = certifi.where()
            if self.settings.mongodb_tls_allow_invalid_certificates:
                kwargs["tlsAllowInvalidCertificates"] = True

        self._client = AsyncMongoClient(self.settings.database_url, **kwargs)
        self._owns_client = True

    async def close(self) -> None:
        if self._client is not None and self._owns_client:
            await self._client.close()
        self._client = None
        self._is_replica_set = None
        self._collections.clear()

    @property
    def client(self) -> AsyncMongoClient:
        if self._client is None:
            self.connect()
        assert self._client is not None
        return self._client

    @property
    def db(self) -> AsyncDatabase:
        return self.client[self.settings.database_name]

    def _col(self, name: str) -> AsyncCollection:
        col = self._collections.get(name)
        if col is None:
            col = self.db[name]
            self._collections[name] = col
        return col

    @property
    def users(self) -> AsyncCollection:
        return self._col("users")

    @property
    def tasks(self) -> AsyncCollection:
        return self._col("tasks")

    @property
    def projects(self) -> AsyncCollection:
        return self._col("projects")

    @property
    def milestones(self) -> AsyncCollection:
        return self._col("milestones")

    @property
    def activity_logs(self) -> AsyncCollection:
        return self._col("activity_logs")

    @property
    def alerts(self) -> AsyncCollection:
        return self._col("alerts")

    @property
    def sessions(self) -> AsyncCollection:
        return self._col("sessions")

    @property
    def auth_tokens(self) -> AsyncCollection:
        return self._col("auth_tokens")

    @property
    def rate_limits(self) -> AsyncCollection:
        return self._col("rate_limits")

    @property
    def migrations(self) -> AsyncCollection:
        return self._col("migrations")

    async def ping(self) -> bool:
        try:
            res = await self.client.admin.command("ping")
            return bool(res.get("ok") == 1)
        except PyMongoError as exc:
            logger.warning("MongoDB ping failed: %s", type(exc).__name__)
            return False

    async def supports_transactions(self) -> bool:
        if self._is_replica_set is not None:
            return self._is_replica_set
        try:
            hello = await self.client.admin.command("hello")
            self._is_replica_set = bool(hello.get("setName"))
        except PyMongoError:
            self._is_replica_set = False
        return self._is_replica_set

    async def run_in_transaction(
        self,
        fn: Callable[[Optional[AsyncClientSession]], Awaitable[T]],
    ) -> T:
        """Execute callback inside a MongoDB transaction when replica-set transactions are available."""
        if await self.supports_transactions():
            async with self.client.start_session() as session:
                async with await session.start_transaction():
                    return await fn(session)
        return await fn(None)

    async def ensure_indexes(self) -> None:
        """Create required database indexes idempotently."""
        try:
            # Users
            await self.users.create_index(
                [("username", ASCENDING)], unique=True, name="uq_users_username"
            )
            await self.users.create_index([("email", ASCENDING)], unique=True, name="uq_users_email")
            await self.users.create_index(
                [("pending_email", ASCENDING)],
                unique=True,
                partialFilterExpression={"pending_email": {"$type": "string"}},
                name="uq_users_pending_email",
            )
            await self.users.create_index(
                [("google_id", ASCENDING)],
                unique=True,
                partialFilterExpression={"google_id": {"$type": "string"}},
                name="uq_users_google_id",
            )

            # Tasks
            await self.tasks.create_index(
                [("user_id", ASCENDING), ("task_key", ASCENDING)],
                unique=True,
                partialFilterExpression={"task_key": {"$type": "string"}},
                name="uq_tasks_user_task_key",
            )
            await self.tasks.create_index(
                [
                    ("user_id", ASCENDING),
                    ("project_id", ASCENDING),
                    ("status", ASCENDING),
                    ("order", ASCENDING),
                ],
                name="ix_tasks_user_project_status_order",
            )
            await self.tasks.create_index(
                [("user_id", ASCENDING), ("created_at", DESCENDING)],
                name="ix_tasks_user_created_at",
            )
            await self.tasks.create_index(
                [("user_id", ASCENDING), ("milestone_id", ASCENDING)],
                name="ix_tasks_user_milestone",
            )

            # Projects
            await self.projects.create_index(
                [("owner_id", ASCENDING), ("created_at", DESCENDING)],
                name="ix_projects_owner_created_at",
            )

            # Milestones
            await self.milestones.create_index(
                [("project_id", ASCENDING), ("created_at", ASCENDING)],
                name="ix_milestones_project_created_at",
            )
            await self.milestones.create_index(
                [("owner_id", ASCENDING), ("project_id", ASCENDING)],
                name="ix_milestones_owner_project",
            )

            # Activity logs
            await self.activity_logs.create_index(
                [("user_id", ASCENDING), ("created_at", DESCENDING)],
                name="ix_activity_user_created_at",
            )
            await self.activity_logs.create_index(
                [("user_id", ASCENDING), ("project_id", ASCENDING), ("created_at", DESCENDING)],
                name="ix_activity_user_project_created_at",
            )

            # Alerts
            await self.alerts.create_index(
                [("user_id", ASCENDING), ("alert_key", ASCENDING)],
                unique=True,
                partialFilterExpression={"alert_key": {"$type": "string"}},
                name="uq_alerts_user_alert_key",
            )
            await self.alerts.create_index(
                [("user_id", ASCENDING), ("created_at", DESCENDING)],
                name="ix_alerts_user_created_at",
            )
            await self.alerts.create_index(
                [("user_id", ASCENDING), ("task_key", ASCENDING)],
                name="ix_alerts_user_task_key",
            )

            # Sessions
            await self.sessions.create_index(
                [("session_id", ASCENDING)], unique=True, name="uq_sessions_session_id"
            )
            await self.sessions.create_index(
                [("refresh_token_hash", ASCENDING)],
                unique=True,
                partialFilterExpression={"refresh_token_hash": {"$type": "string"}},
                name="uq_sessions_refresh_hash",
            )
            await self.sessions.create_index(
                [("user_id", ASCENDING), ("revoked_at", ASCENDING)],
                name="ix_sessions_user_revoked",
            )
            await self.sessions.create_index(
                [("expires_at", ASCENDING)], expireAfterSeconds=0, name="ttl_sessions_expires_at"
            )

            # Auth tokens (verification, password reset, OAuth state/handoff, WS tickets)
            await self.auth_tokens.create_index(
                [("token_hash", ASCENDING)], unique=True, name="uq_auth_tokens_hash"
            )
            await self.auth_tokens.create_index(
                [("purpose", ASCENDING), ("user_id", ASCENDING), ("used_at", ASCENDING)],
                name="ix_auth_tokens_purpose_user_used",
            )
            await self.auth_tokens.create_index(
                [("expires_at", ASCENDING)], expireAfterSeconds=0, name="ttl_auth_tokens_expires_at"
            )

            # Rate limits
            await self.rate_limits.create_index(
                [("key", ASCENDING)], unique=True, name="uq_rate_limits_key"
            )
            await self.rate_limits.create_index(
                [("expires_at", ASCENDING)], expireAfterSeconds=0, name="ttl_rate_limits_expires_at"
            )
        except OperationFailure as exc:
            logger.error(
                "Index creation failed (code=%s). Legacy duplicate records may require running migrations first.",
                getattr(exc, "code", None),
            )
            raise


def get_db_manager(request: Request) -> DatabaseManager:
    """FastAPI dependency returning the app-scoped DatabaseManager."""
    return request.app.state.db_manager
