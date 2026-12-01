from __future__ import annotations

import argparse
import asyncio
import json
import logging
import sys
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from bson import ObjectId

# Ensure backend root is importable when executed directly as a script
_BACKEND_ROOT = Path(__file__).resolve().parent.parent
if str(_BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(_BACKEND_ROOT))

from core.config import get_settings
from core.database import DatabaseManager
from schemas.milestone import MILESTONE_STATUS_MAP
from schemas.project import PROJECT_PRIORITY_MAP, PROJECT_STATUS_MAP
from schemas.task import TASK_PRIORITY_MAP, TASK_STATUS_MAP

logger = logging.getLogger(__name__)

MIGRATION_VERSION = "2026_12_01_v1_harden_integrity"


@dataclass
class MigrationReport:
    version: str = MIGRATION_VERSION
    dry_run: bool = True
    users_updated: int = 0
    tasks_updated: int = 0
    projects_updated: int = 0
    milestones_updated: int = 0
    alerts_updated: int = 0
    duplicate_usernames: list[str] = field(default_factory=list)
    duplicate_emails: list[str] = field(default_factory=list)
    duplicate_pending_emails: list[str] = field(default_factory=list)
    duplicate_google_ids: list[str] = field(default_factory=list)
    duplicate_task_keys: list[dict[str, Any]] = field(default_factory=list)
    orphaned_tasks: list[dict[str, Any]] = field(default_factory=list)
    invalid_task_milestones: list[dict[str, Any]] = field(default_factory=list)
    orphaned_milestones: list[dict[str, Any]] = field(default_factory=list)
    duplicate_alert_keys: list[dict[str, Any]] = field(default_factory=list)

    @property
    def has_conflicts(self) -> bool:
        return bool(
            self.duplicate_usernames
            or self.duplicate_emails
            or self.duplicate_pending_emails
            or self.duplicate_google_ids
            or self.duplicate_task_keys
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "version": self.version,
            "dry_run": self.dry_run,
            "has_conflicts": self.has_conflicts,
            "updates": {
                "users": self.users_updated,
                "tasks": self.tasks_updated,
                "projects": self.projects_updated,
                "milestones": self.milestones_updated,
                "alerts": self.alerts_updated,
            },
            "conflicts": {
                "duplicate_usernames": self.duplicate_usernames,
                "duplicate_emails": self.duplicate_emails,
                "duplicate_pending_emails": self.duplicate_pending_emails,
                "duplicate_google_ids": self.duplicate_google_ids,
                "duplicate_task_keys": self.duplicate_task_keys,
                "duplicate_alert_keys": self.duplicate_alert_keys,
            },
            "orphaned_references": {
                "orphaned_tasks": self.orphaned_tasks,
                "invalid_task_milestones": self.invalid_task_milestones,
                "orphaned_milestones": self.orphaned_milestones,
            },
        }


async def run_migration(db: DatabaseManager, *, dry_run: bool = False) -> MigrationReport:
    """Inspect legacy documents, report ambiguities/orphans, and safely normalize metadata.

    Never automatically deletes, merges, or reassigns conflicting or orphaned records.
    """
    report = MigrationReport(dry_run=dry_run)
    now_iso = datetime.now(timezone.utc).isoformat()

    # 1. Users: detect duplicates first, then backfill verification/security metadata
    users = await db.users.find({}).to_list(length=None)
    by_username: dict[str, list[dict[str, Any]]] = defaultdict(list)
    by_email: dict[str, list[dict[str, Any]]] = defaultdict(list)
    by_pending_email: dict[str, list[dict[str, Any]]] = defaultdict(list)
    by_google_id: dict[str, list[dict[str, Any]]] = defaultdict(list)

    for u in users:
        uname = str(u.get("username", "")).strip()
        if uname:
            by_username[uname].append(u)
        email = str(u.get("email", "")).strip().lower()
        if email:
            by_email[email].append(u)
        pending_email = u.get("pending_email")
        if isinstance(pending_email, str) and pending_email.strip():
            by_pending_email[pending_email.strip().lower()].append(u)
        gid = u.get("google_id")
        if isinstance(gid, str) and gid.strip():
            by_google_id[gid.strip()].append(u)

    report.duplicate_usernames = sorted(k for k, v in by_username.items() if len(v) > 1)
    report.duplicate_emails = sorted(k for k, v in by_email.items() if len(v) > 1)
    report.duplicate_pending_emails = sorted(k for k, v in by_pending_email.items() if len(v) > 1)
    report.duplicate_google_ids = sorted(k for k, v in by_google_id.items() if len(v) > 1)

    dup_email_set = set(report.duplicate_emails)
    for u in users:
        updates: dict[str, Any] = {}
        raw_email = u.get("email")
        if isinstance(raw_email, str):
            norm_email = raw_email.strip().lower()
            if norm_email != raw_email and norm_email not in dup_email_set:
                updates["email"] = norm_email

        if "email_verified" not in u:
            # Never mark unverified legacy emails as verified; mark legacy_unverified so existing users are not locked out
            updates["email_verified"] = False
            updates["legacy_unverified"] = True
        elif "legacy_unverified" not in u:
            updates["legacy_unverified"] = False

        if "token_version" not in u:
            updates["token_version"] = 0
        if "is_active" not in u:
            updates["is_active"] = True
        if "pending_email" not in u:
            updates["pending_email"] = None
        if "auth_provider" not in u:
            has_google = bool(u.get("google_id"))
            has_pw = bool(u.get("hashed_password"))
            if has_google and has_pw:
                updates["auth_provider"] = "local+google"
            elif has_google:
                updates["auth_provider"] = "google"
            else:
                updates["auth_provider"] = "local"
        if "created_at" not in u or not u.get("created_at"):
            updates["created_at"] = now_iso

        if updates:
            report.users_updated += 1
            if not dry_run:
                await db.users.update_one({"_id": u["_id"]}, {"$set": updates})

    # 2. Projects: normalize priority/status/created_at and map owned project IDs
    projects = await db.projects.find({}).to_list(length=None)
    project_owners: dict[str, str] = {}
    for proj in projects:
        pid = str(proj["_id"])
        project_owners[pid] = str(proj.get("owner_id", ""))
        updates = {}
        raw_prio = proj.get("priority")
        if isinstance(raw_prio, str):
            norm_prio = PROJECT_PRIORITY_MAP.get(raw_prio.strip().lower())
            if norm_prio and norm_prio != raw_prio:
                updates["priority"] = norm_prio
        raw_status = proj.get("status")
        if isinstance(raw_status, str):
            norm_status = PROJECT_STATUS_MAP.get(raw_status.strip().lower())
            if norm_status and norm_status != raw_status:
                updates["status"] = norm_status
        if updates:
            report.projects_updated += 1
            if not dry_run:
                await db.projects.update_one({"_id": proj["_id"]}, {"$set": updates})

    # 3. Milestones: detect orphans and backfill owner_id & normalized status
    milestones = await db.milestones.find({}).to_list(length=None)
    milestone_projects: dict[str, str] = {}
    for ms in milestones:
        mid = str(ms["_id"])
        pid = str(ms.get("project_id", "")).strip()
        if not pid or not ObjectId.is_valid(pid) or pid not in project_owners:
            report.orphaned_milestones.append({"milestone_id": mid, "project_id": pid})
            continue
        milestone_projects[mid] = pid
        owner = project_owners[pid]
        updates = {}
        if ms.get("owner_id") != owner:
            updates["owner_id"] = owner
        raw_status = ms.get("status")
        if isinstance(raw_status, str):
            norm_status = MILESTONE_STATUS_MAP.get(raw_status.strip().lower())
            if norm_status and norm_status != raw_status:
                updates["status"] = norm_status
        if updates:
            report.milestones_updated += 1
            if not dry_run:
                await db.milestones.update_one({"_id": ms["_id"]}, {"$set": updates})

    # 4. Tasks: detect task_key collisions, orphaned projects, invalid milestone refs, and normalize fields
    tasks = await db.tasks.find({}).to_list(length=None)
    task_key_groups: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for t in tasks:
        owner = str(t.get("user_id", ""))
        tid = t.get("id")
        if tid is not None:
            task_key_groups[(owner, str(tid))].append(t)

    colliding_keys = {k for k, v in task_key_groups.items() if len(v) > 1}
    for owner, tkey in sorted(colliding_keys):
        report.duplicate_task_keys.append(
            {
                "user_id": owner,
                "task_key": tkey,
                "count": len(task_key_groups[(owner, tkey)]),
            }
        )

    for t in tasks:
        owner = str(t.get("user_id", ""))
        tid = t.get("id")
        tkey = str(tid) if tid is not None else None
        pid = t.get("project_id")
        mid = t.get("milestone_id")

        if pid:
            if pid not in project_owners or project_owners[pid] != owner:
                report.orphaned_tasks.append({"task_id": tid, "user_id": owner, "project_id": pid})
        if mid:
            if not pid or mid not in milestone_projects or milestone_projects[mid] != pid:
                report.invalid_task_milestones.append(
                    {"task_id": tid, "user_id": owner, "project_id": pid, "milestone_id": mid}
                )

        updates = {}
        if tkey and (owner, tkey) not in colliding_keys and t.get("task_key") != tkey:
            updates["task_key"] = tkey
        raw_status = t.get("status")
        if isinstance(raw_status, str):
            norm_status = TASK_STATUS_MAP.get(raw_status.strip().lower())
            if norm_status and norm_status != raw_status:
                updates["status"] = norm_status
        raw_prio = t.get("priority")
        if isinstance(raw_prio, str):
            norm_prio = TASK_PRIORITY_MAP.get(raw_prio.strip().lower())
            if norm_prio and norm_prio != raw_prio:
                updates["priority"] = norm_prio
        if t.get("order") is None:
            updates["order"] = 0

        if updates:
            report.tasks_updated += 1
            if not dry_run:
                await db.tasks.update_one({"_id": t["_id"]}, {"$set": updates})

    # 5. Alerts: backfill alert_key/task_key/kind/dismissed safely without colliding
    alerts = await db.alerts.find({}).to_list(length=None)
    seen_alert_keys: dict[tuple[str, str], list[ObjectId]] = defaultdict(list)
    for alert in alerts:
        user_id = str(alert.get("user_id", ""))
        akey = alert.get("alert_key")
        if not akey:
            legacy_aid = str(alert.get("alert_id") or alert["_id"])
            if legacy_aid.startswith("overdue_"):
                tkey = legacy_aid[len("overdue_") :]
                akey = f"overdue:{tkey}:legacy"
            elif legacy_aid.startswith("approaching_"):
                tkey = legacy_aid[len("approaching_") :]
                akey = f"approaching:{tkey}:legacy"
            else:
                akey = f"legacy:{alert['_id']}"
        seen_alert_keys[(user_id, str(akey))].append(alert["_id"])

    dup_alert_keys = {k for k, v in seen_alert_keys.items() if len(v) > 1}
    for user_id, akey in sorted(dup_alert_keys):
        report.duplicate_alert_keys.append({"user_id": user_id, "alert_key": akey})

    for alert in alerts:
        user_id = str(alert.get("user_id", ""))
        legacy_aid = str(alert.get("alert_id") or alert["_id"])
        updates = {}
        derived_key = alert.get("alert_key")
        derived_kind = alert.get("kind")
        derived_tkey = alert.get("task_key")

        if not derived_key:
            if legacy_aid.startswith("overdue_"):
                derived_tkey = derived_tkey or legacy_aid[len("overdue_") :]
                derived_kind = derived_kind or "overdue"
                derived_key = f"overdue:{derived_tkey}:legacy"
            elif legacy_aid.startswith("approaching_"):
                derived_tkey = derived_tkey or legacy_aid[len("approaching_") :]
                derived_kind = derived_kind or "approaching"
                derived_key = f"approaching:{derived_tkey}:legacy"
            else:
                derived_kind = derived_kind or alert.get("type", "info")
                derived_key = f"legacy:{alert['_id']}"

        if (user_id, str(derived_key)) not in dup_alert_keys and alert.get("alert_key") != derived_key:
            updates["alert_key"] = derived_key
        if derived_kind and alert.get("kind") != derived_kind:
            updates["kind"] = derived_kind
        if derived_tkey and alert.get("task_key") != derived_tkey:
            updates["task_key"] = derived_tkey
        if "dismissed" not in alert:
            updates["dismissed"] = False

        if updates:
            report.alerts_updated += 1
            if not dry_run:
                await db.alerts.update_one({"_id": alert["_id"]}, {"$set": updates})

    if not dry_run:
        await db.migrations.update_one(
            {"_id": MIGRATION_VERSION},
            {
                "$set": {
                    "version": MIGRATION_VERSION,
                    "applied_at": now_iso,
                    "report": report.to_dict(),
                }
            },
            upsert=True,
        )

    return report


async def _cli_main(dry_run: bool, ensure_indexes: bool) -> int:
    settings = get_settings()
    db = DatabaseManager(settings)
    db.connect()
    try:
        report = await run_migration(db, dry_run=dry_run)
        if ensure_indexes and not dry_run:
            if report.has_conflicts:
                print(
                    "Skipping index creation because duplicate conflicts were detected. "
                    "Resolve conflicts manually first.",
                    file=sys.stderr,
                )
                print(json.dumps(report.to_dict(), indent=2))
                return 2
            await db.ensure_indexes()
        print(json.dumps(report.to_dict(), indent=2))
        return 2 if report.has_conflicts else 0
    finally:
        await db.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="PlanNex database migration runner")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Inspect and report changes/conflicts without modifying database records.",
    )
    parser.add_argument(
        "--ensure-indexes",
        action="store_true",
        help="Create required database indexes after applying migration (ignored on --dry-run).",
    )
    args = parser.parse_args()
    exit_code = asyncio.run(_cli_main(dry_run=args.dry_run, ensure_indexes=args.ensure_indexes))
    sys.exit(exit_code)


if __name__ == "__main__":
    main()
