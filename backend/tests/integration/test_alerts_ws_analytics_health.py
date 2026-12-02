from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from bson import ObjectId
from starlette.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from core.config import Settings
from core.database import DatabaseManager
from core.security import hash_password
from migrations.runner import run_migration
from services.alert_service import evaluate_deadline_alerts
from tests.conftest import FakeEmailService, register_and_verify_user


@pytest.mark.integration
async def test_deadline_alerts_lifecycle_dedup_dismissal_and_isolation(
    client: httpx.AsyncClient,
    fake_email_service: FakeEmailService,
    mongo_db_manager: DatabaseManager,
    test_settings: Settings,
) -> None:
    clock = datetime.now(timezone.utc).replace(hour=12, minute=0, second=0, microsecond=0)
    today = clock.date()
    yesterday = (today - timedelta(days=1)).isoformat()
    tomorrow = (today + timedelta(days=1)).isoformat()
    future = (today + timedelta(days=24)).isoformat()
    last_month = (today - timedelta(days=30)).isoformat()

    alice = await register_and_verify_user(
        client, fake_email_service, username="alert_alice", email="aa@example.com"
    )
    bob = await register_and_verify_user(
        client, fake_email_service, username="alert_bob", email="ab@example.com"
    )

    # Create overdue, due-today, future, and completed tasks relative to the test clock.
    await client.post(
        "/api/v1/tasks",
        json={"id": 1001, "title": "Overdue Task", "status": "todo", "due_date": yesterday},
        headers=alice["headers"],
    )
    await client.post(
        "/api/v1/tasks",
        json={"id": 1002, "title": "Due Today", "status": "todo", "due_date": today.isoformat()},
        headers=alice["headers"],
    )
    await client.post(
        "/api/v1/tasks",
        json={"id": 1003, "title": "Future Task", "status": "todo", "due_date": future},
        headers=alice["headers"],
    )
    await client.post(
        "/api/v1/tasks",
        json={"id": 1004, "title": "Done Old Task", "status": "done", "due_date": last_month},
        headers=alice["headers"],
    )

    # Evaluate with a deterministic midday clock concurrently.
    await asyncio.gather(
        evaluate_deadline_alerts(mongo_db_manager, test_settings, user_id="alert_alice", now=clock),
        evaluate_deadline_alerts(mongo_db_manager, test_settings, user_id="alert_alice", now=clock),
    )

    alerts_res = await client.get("/api/v1/alerts", headers=alice["headers"])
    assert alerts_res.status_code == 200
    alerts = alerts_res.json()
    task_ids = {a["task_id"] for a in alerts}
    assert task_ids == {1001, 1002}
    assert len([a for a in alerts if a["task_id"] == 1001]) == 1

    # Bob cannot see or read/delete Alice's alerts
    assert (await client.get("/api/v1/alerts", headers=bob["headers"])).json() == []
    first_alert_id = alerts[0]["id"]
    assert (
        await client.put(f"/api/v1/alerts/{first_alert_id}/read", headers=bob["headers"])
    ).status_code == 404
    assert (
        await client.put("/api/v1/alerts/invalid-id/read", headers=alice["headers"])
    ).status_code == 400
    assert (
        await client.put(f"/api/v1/alerts/{ObjectId()}/read", headers=alice["headers"])
    ).status_code == 404

    # Mark read & dismiss individual alert -> does NOT regenerate on next GET!
    assert (
        await client.put(f"/api/v1/alerts/{first_alert_id}/read", headers=alice["headers"])
    ).status_code == 200
    assert (
        await client.delete(f"/api/v1/alerts/{first_alert_id}", headers=alice["headers"])
    ).status_code == 200
    after_dismiss = (await client.get("/api/v1/alerts", headers=alice["headers"])).json()
    assert all(a["id"] != first_alert_id for a in after_dismiss)

    # Clear all persists dismissal
    assert (await client.delete("/api/v1/alerts/clear", headers=alice["headers"])).status_code == 200
    assert (await client.get("/api/v1/alerts", headers=alice["headers"])).json() == []

    # Changing due date to tomorrow creates a new alert; completing cleans up; reopening re-evaluates.
    await client.put(
        "/api/v1/tasks/1002",
        json={"due_date": tomorrow},
        headers=alice["headers"],
    )
    await evaluate_deadline_alerts(mongo_db_manager, test_settings, user_id="alert_alice", now=clock)
    updated_alerts = (await client.get("/api/v1/alerts", headers=alice["headers"])).json()
    assert any(a["task_id"] == 1002 and a["type"] == "info" for a in updated_alerts)

    # Complete task 1002 -> deadline alert cleaned up
    await client.put("/api/v1/tasks/1002", json={"status": "done"}, headers=alice["headers"])
    await evaluate_deadline_alerts(mongo_db_manager, test_settings, user_id="alert_alice", now=clock)
    after_done = (await client.get("/api/v1/alerts", headers=alice["headers"])).json()
    assert not any(a["task_id"] == 1002 and a["type"] == "info" for a in after_done)

    # Reopen task 1002 -> deadline alert returns
    await client.put("/api/v1/tasks/1002", json={"status": "todo"}, headers=alice["headers"])
    await evaluate_deadline_alerts(mongo_db_manager, test_settings, user_id="alert_alice", now=clock)
    after_reopen = (await client.get("/api/v1/alerts", headers=alice["headers"])).json()
    assert any(a["task_id"] == 1002 and a["type"] == "info" for a in after_reopen)


@pytest.mark.integration
def test_websocket_authentication_impersonation_tickets_and_persistence(
    sync_client: TestClient,
    fake_email_service: FakeEmailService,
) -> None:
    # Probe DB availability through /readyz
    ready = sync_client.get("/readyz")
    if ready.status_code != 200:
        pytest.skip("Local MongoDB instance is not available for WebSocket integration tests.")

    assert sync_client.get("/healthz").status_code == 200

    # Register & verify two users
    for uname, mail in [("ws_alice", "wsa@example.com"), ("ws_bob", "wsb@example.com")]:
        r = sync_client.post(
            "/register", json={"username": uname, "email": mail, "password": "Password123!"}
        )
        assert r.status_code == 201
        tok = fake_email_service.sent[-1].extract_token()
        assert tok
        assert sync_client.post("/auth/verify-email", json={"token": tok}).status_code == 200

    alice_login = sync_client.post(
        "/login", data={"username": "ws_alice", "password": "Password123!"}
    ).json()
    alice_headers = {"Authorization": f"Bearer {alice_login['access_token']}"}

    # Unauthenticated WS rejected
    with pytest.raises(WebSocketDisconnect) as exc_info:
        with sync_client.websocket_connect("/ws/notifications/ws_alice"):
            pass
    assert exc_info.value.code == 1008

    # Query ?token=JWT rejected (never accept long-lived JWT in URL)
    with pytest.raises(WebSocketDisconnect) as exc_info:
        with sync_client.websocket_connect(
            f"/ws/notifications/ws_alice?token={alice_login['access_token']}"
        ):
            pass
    assert exc_info.value.code == 1008

    # Disallowed browser Origin rejected
    t_orig = sync_client.post("/api/v1/alerts/ws-ticket", headers=alice_headers).json()["ticket"]
    with pytest.raises(WebSocketDisconnect) as exc_info:
        with sync_client.websocket_connect(
            f"/ws/notifications/ws_alice?ticket={t_orig}",
            headers={"Origin": "https://evil.example"},
        ):
            pass
    assert exc_info.value.code == 1008

    # Impersonation rejected (Alice's ticket cannot connect to Bob's stream)
    t_imp = sync_client.post("/api/v1/alerts/ws-ticket", headers=alice_headers).json()["ticket"]
    with pytest.raises(WebSocketDisconnect) as exc_info:
        with sync_client.websocket_connect(f"/ws/notifications/ws_bob?ticket={t_imp}"):
            pass
    assert exc_info.value.code == 1008

    # Valid single-use ticket connects cleanly and receives task update notification across multiple connections
    t1 = sync_client.post("/api/v1/alerts/ws-ticket", headers=alice_headers).json()["ticket"]
    t2 = sync_client.post("/api/v1/alerts/ws-ticket", headers=alice_headers).json()["ticket"]

    with (
        sync_client.websocket_connect(
            f"/ws/notifications/ws_alice?ticket={t1}",
            headers={"Origin": "http://localhost:3000"},
        ) as ws1,
        sync_client.websocket_connect(
            f"/ws/notifications/ws_alice?ticket={t2}",
            headers={"Origin": "http://localhost:3000"},
        ) as ws2,
    ):
        # Ticket cannot be reused
        with pytest.raises(WebSocketDisconnect):
            with sync_client.websocket_connect(f"/ws/notifications/ws_alice?ticket={t1}"):
                pass

        # Heartbeat ping -> pong (arbitrary echo removed)
        ws1.send_text("ping")
        assert ws1.receive_text() == "pong"

        # Task creation & update pushes notification to both sockets AND persists to MongoDB
        sync_client.post("/api/v1/tasks", json={"id": 8881, "title": "WS Task"}, headers=alice_headers)
        sync_client.put("/api/v1/tasks/8881", json={"status": "in-progress"}, headers=alice_headers)
        msg1 = ws1.receive_json()
        msg2 = ws2.receive_json()
        assert msg1["type"] == "task_update"
        assert msg2["task_id"] == 8881

    # Persisted notification still retrievable after disconnecting
    persisted = sync_client.get("/api/v1/alerts", headers=alice_headers).json()
    assert any(a["type"] == "task_update" and a["task_id"] == 8881 for a in persisted)


@pytest.mark.integration
async def test_monthly_analytics_user_isolation_and_invalid_legacy_timestamps(
    client: httpx.AsyncClient,
    fake_email_service: FakeEmailService,
    mongo_db_manager: DatabaseManager,
) -> None:
    alice = await register_and_verify_user(
        client, fake_email_service, username="ana_alice", email="anaa@example.com"
    )
    bob = await register_and_verify_user(
        client, fake_email_service, username="ana_bob", email="anab@example.com"
    )

    now_iso = datetime.now(timezone.utc).isoformat()
    await mongo_db_manager.tasks.insert_many(
        [
            {"id": 1, "task_key": "1", "title": "Valid", "user_id": "ana_alice", "created_at": now_iso},
            {
                "id": 2,
                "task_key": "2",
                "title": "Bad TS",
                "user_id": "ana_alice",
                "created_at": "not-a-date",
            },
            {"id": 3, "task_key": "3", "title": "Bob Task", "user_id": "ana_bob", "created_at": now_iso},
        ]
    )

    res = await client.get("/analytics/monthly-tasks", headers=alice["headers"])
    assert res.status_code == 200
    data = res.json()
    assert len(data) == 6
    assert len({(d["year"], d["month"]) for d in data}) == 6
    assert sum(d["task"] for d in data) == 1

    bob_res = await client.get("/analytics/monthly-tasks", headers=bob["headers"])
    assert sum(d["task"] for d in bob_res.json()) == 1


@pytest.mark.integration
async def test_migration_runner_dry_run_idempotency_and_legacy_repair(
    mongo_db_manager: DatabaseManager,
) -> None:
    proj_oid = ObjectId()
    ms_oid = ObjectId()
    orphan_ms_oid = ObjectId()

    await mongo_db_manager.users.insert_one(
        {
            "username": "legacy_u",
            "email": "LegacyUser@Example.COM",
            "hashed_password": hash_password("StrongPass123"),
        }
    )
    await mongo_db_manager.projects.insert_one(
        {
            "_id": proj_oid,
            "name": "Legacy Project",
            "owner_id": "legacy_u",
            "priority": "high",
            "status": "inprogress",
        }
    )
    await mongo_db_manager.milestones.insert_many(
        [
            {"_id": ms_oid, "name": "Valid MS", "project_id": str(proj_oid), "status": "pending"},
            {
                "_id": orphan_ms_oid,
                "name": "Orphan MS",
                "project_id": str(ObjectId()),
                "status": "pending",
            },
        ]
    )
    await mongo_db_manager.tasks.insert_many(
        [
            {
                "id": 100,
                "title": "Legacy Task",
                "user_id": "legacy_u",
                "status": "inprogress",
                "priority": "High",
                "project_id": str(proj_oid),
                "milestone_id": str(ms_oid),
            },
            {
                "id": 101,
                "title": "Orphan Task",
                "user_id": "legacy_u",
                "status": "completed",
                "project_id": str(ObjectId()),
            },
        ]
    )

    # Dry run does not mutate DB
    dry_report = await run_migration(mongo_db_manager, dry_run=True)
    assert dry_report.users_updated == 1
    assert len(dry_report.orphaned_milestones) == 1
    assert len(dry_report.orphaned_tasks) == 1
    u_before = await mongo_db_manager.users.find_one({"username": "legacy_u"})
    assert "email_verified" not in u_before

    # Real run normalizes metadata safely without deleting orphaned user data
    apply_report = await run_migration(mongo_db_manager, dry_run=False)
    assert apply_report.users_updated == 1
    assert apply_report.tasks_updated == 2

    u_after = await mongo_db_manager.users.find_one({"username": "legacy_u"})
    assert u_after["email"] == "legacyuser@example.com"
    assert u_after["email_verified"] is False  # Never silently marked verified
    assert u_after["legacy_unverified"] is True

    t_after = await mongo_db_manager.tasks.find_one({"id": 100})
    assert t_after["task_key"] == "100"
    assert t_after["status"] == "in-progress"
    assert t_after["priority"] == "high"
    assert await mongo_db_manager.tasks.count_documents({"user_id": "legacy_u"}) == 2  # Orphan preserved

    # Repeated execution is idempotent
    second_report = await run_migration(mongo_db_manager, dry_run=False)
    assert second_report.users_updated == 0
    assert second_report.tasks_updated == 0
    assert second_report.projects_updated == 0
    assert second_report.milestones_updated == 0
