"""Explicitly invoked local development diagnostic script (never imported by pytest)."""

from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path
from urllib.parse import urlparse

_BACKEND_ROOT = Path(__file__).resolve().parent.parent
if str(_BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(_BACKEND_ROOT))

from core.config import get_settings
from core.database import DatabaseManager


def _is_local_uri(uri: str) -> bool:
    parsed = urlparse(uri)
    host = (parsed.hostname or "").lower()
    return host in {"127.0.0.1", "localhost", "::1", "mongo"}


async def inspect_local_db(allow_nonlocal: bool) -> int:
    settings = get_settings()
    if settings.app_env == "production":
        print("Refusing to run dev script in APP_ENV=production.", file=sys.stderr)
        return 1
    if not settings.database_url:
        print("DATABASE_URL is not configured.", file=sys.stderr)
        return 1
    if not allow_nonlocal and not _is_local_uri(settings.database_url):
        print(
            "Refusing to connect to non-local DATABASE_URL without --allow-nonlocal.",
            file=sys.stderr,
        )
        return 1

    db = DatabaseManager(settings)
    db.connect()
    try:
        ok = await db.ping()
        print(f"Database ping: {'ok' if ok else 'failed'} (db={settings.database_name})")
        if not ok:
            return 1
        print(
            f"Counts -> users={await db.users.count_documents({})}, "
            f"projects={await db.projects.count_documents({})}, "
            f"tasks={await db.tasks.count_documents({})}, "
            f"milestones={await db.milestones.count_documents({})}"
        )
        return 0
    finally:
        await db.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="Safe local development DB inspection tool")
    parser.add_argument(
        "--allow-nonlocal",
        action="store_true",
        help="Allow running against a non-local database URI (still blocked in production).",
    )
    args = parser.parse_args()
    sys.exit(asyncio.run(inspect_local_db(args.allow_nonlocal)))


if __name__ == "__main__":
    main()
