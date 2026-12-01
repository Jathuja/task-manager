from __future__ import annotations

import time
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import httpx
import pytest
from fastapi import FastAPI
from starlette.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from core.database import DatabaseManager
from main import create_app
from migrations.runner import run_migration
from services.alert_service import _try_acquire_scheduler_lease, evaluate_deadline_alerts
from services.storage_service import ProfileStorageService
from tests.conftest import FakeEmailService, make_test_settings, register_and_verify_user


@pytest.mark.integration
async def test_health_readiness_when_db_down_and_root_endpoint(
    client: httpx.AsyncClient,
    mongo_db_manager: DatabaseManager,
    monkeypatch,
) -> None:
    root = await client.get("/")
    assert root.status_code == 200
    assert (await client.get("/healthz")).status_code == 200
    assert (await client.get("/readyz")).status_code == 200

    async def fail_ping():
        return False

    monkeypatch.setattr(mongo_db_manager, "ping", fail_ping)
    assert (await client.get("/healthz")).status_code == 200
    down = await client.get("/readyz")
    assert down.status_code == 503
    assert "mongodb" not in down.text.lower()


@pytest.mark.integration
async def test_mongo_rate_limiter_and_proxy_headers(
    mongo_db_manager: DatabaseManager,
    fake_email_service: FakeEmailService,
    tmp_path,
) -> None:
    settings = make_test_settings(
        db_name=mongo_db_manager.settings.database_name,
        upload_dir=tmp_path / "uploads",
        rate_limit_enabled=True,
        rate_limit_backend="mongodb",
        trust_proxy_headers=True,
    )
    app: FastAPI = create_app(
        settings=settings,
        db_manager=mongo_db_manager,
        email_service=fake_email_service,
        storage_service=ProfileStorageService(settings),
    )
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://testserver"
    ) as ac:
        for _ in range(15):
            r = await ac.post(
                "/login",
                data={"username": "nobody", "password": "wrong"},
                headers={"X-Forwarded-For": "203.0.113.10"},
            )
            assert r.status_code == 401
        blocked = await ac.post(
            "/login",
            data={"username": "nobody", "password": "wrong"},
            headers={"X-Forwarded-For": "203.0.113.10"},
        )
        assert blocked.status_code == 429

        # Different client IP is not blocked
        other_ip = await ac.post(
            "/login",
            data={"username": "nobody", "password": "wrong"},
            headers={"X-Forwarded-For": "203.0.113.11"},
        )
        assert other_ip.status_code == 401


@pytest.mark.integration
async def test_projects_milestones_tasks_additional_edge_cases(
    client: httpx.AsyncClient,
    fake_email_service: FakeEmailService,
    mongo_db_manager: DatabaseManager,
) -> None:
    alice = await register_and_verify_user(
        client, fake_email_service, username="edge_a", email="edgea@example.com"
    )
    bob = await register_and_verify_user(
        client, fake_email_service, username="edge_b", email="edgeb@example.com"
    )

    p1 = (
        await client.post(
            "/api/v1/projects",
            json={"name": "Work", "category": "Startup", "description": "desc"},
            headers=alice["headers"],
        )
    ).json()
    p2 = (
        await client.post(
            "/api/v1/projects",
            json={"name": "Study", "category": "Academic"},
            headers=alice["headers"],
        )
    ).json()

    # Category filter and project PUT partial update + null description clear
    filtered = await client.get("/api/v1/projects?category=Academic", headers=alice["headers"])
    assert len(filtered.json()) == 1
    assert filtered.json()[0]["id"] == p2["id"]

    up_p1 = await client.put(
        f"/api/v1/projects/{p1['id']}",
        json={"status": "Completed", "description": None},
        headers=alice["headers"],
    )
    assert up_p1.status_code == 200
    assert up_p1.json()["name"] == "Work"
    assert up_p1.json()["status"] == "Completed"
    assert up_p1.json()["description"] is None

    # Empty project progress returns []
    empty_prog = await client.get(f"/api/v1/tasks/progress/{p2['id']}", headers=alice["headers"])
    assert empty_prog.status_code == 200
    assert empty_prog.json() == []

    # Milestone in p1; cross-project milestone assignment & project move detaching milestone
    ms1 = (
        await client.post(
            "/api/v1/milestones",
            json={"name": "MS1", "project_id": p1["id"], "due_date": "2026-12-30"},
            headers=alice["headers"],
        )
    ).json()

    # Cross-user milestone update/delete returns 404; invalid ID returns 400
    assert (
        await client.put(f"/api/v1/milestones/{ms1['id']}", json={"name": "X"}, headers=bob["headers"])
    ).status_code == 404
    assert (
        await client.delete(f"/api/v1/milestones/{ms1['id']}", headers=bob["headers"])
    ).status_code == 404
    assert (
        await client.put("/api/v1/milestones/bad-oid", json={"name": "X"}, headers=alice["headers"])
    ).status_code == 400

    # Clear due_date on milestone update
    ms_clear = await client.put(
        f"/api/v1/milestones/{ms1['id']}", json={"due_date": None}, headers=alice["headers"]
    )
    assert ms_clear.status_code == 200
    assert ms_clear.json()["due_date"] is None

    # Task assigned to p2 cannot use milestone from p1
    bad_rel = await client.post(
        "/api/v1/tasks",
        json={"title": "Mismatch", "project_id": p2["id"], "milestone_id": ms1["id"]},
        headers=alice["headers"],
    )
    assert bad_rel.status_code == 400

    # Create task without id (auto-generated) under p1 + ms1, then move to p2 without milestone -> detaches ms1
    auto_task = await client.post(
        "/api/v1/tasks",
        json={"title": "Auto ID Task", "project_id": p1["id"], "milestone_id": ms1["id"]},
        headers=alice["headers"],
    )
    assert auto_task.status_code == 201
    tid = auto_task.json()["id"]
    moved = await client.put(
        f"/api/v1/tasks/{tid}", json={"project_id": p2["id"]}, headers=alice["headers"]
    )
    assert moved.status_code == 200
    assert moved.json()["project_id"] == p2["id"]
    assert moved.json()["milestone_id"] is None

    # Google-only user password change rejected cleanly with 400 (no runtime 500)
    app_g = client._transport.app  # type: ignore[attr-defined]
    app_g.state.google_id_token_verifier = lambda tok, aud: {
        "iss": "https://accounts.google.com",
        "aud": "test-mobile-client-id.apps.googleusercontent.com",
        "sub": "g-pw-sub",
        "email": "g_pw_test@example.com",
        "email_verified": True,
        "name": "G User",
    }
    g_auth = await client.post(
        "/auth/google/mobile", json={"id_token": "valid-google-mobile-id-token-0123456789"}
    )
    assert g_auth.status_code == 200
    g_headers = {"Authorization": f"Bearer {g_auth.json()['access_token']}"}
    g_pw_upd = await client.put(
        "/users/update",
        json={"old_password": "anything", "password": "NewPassword123"},
        headers=g_headers,
    )
    assert g_pw_upd.status_code == 400


@pytest.mark.integration
async def test_deadline_timezone_boundary_scheduler_lease_and_migration_conflicts(
    mongo_db_manager: DatabaseManager,
    tmp_path,
) -> None:
    # 2026-12-01T19:00:00Z is already 2026-12-02T00:30:00 in Asia/Kolkata (+05:30)!
    ist_settings = make_test_settings(
        db_name=mongo_db_manager.settings.database_name,
        upload_dir=tmp_path / "uploads",
        deadline_timezone="Asia/Kolkata",
    )
    utc_now = datetime(2026, 12, 1, 19, 0, tzinfo=timezone.utc)
    assert utc_now.astimezone(ZoneInfo("Asia/Kolkata")).date().isoformat() == "2026-12-02"

    await mongo_db_manager.tasks.insert_one(
        {
            "id": 9001,
            "task_key": "9001",
            "title": "TZ Overdue",
            "user_id": "tz_user",
            "status": "todo",
            "due_date": "2026-12-01",
        }
    )
    created = await evaluate_deadline_alerts(
        mongo_db_manager, ist_settings, user_id="tz_user", now=utc_now
    )
    assert created == 1
    alert = await mongo_db_manager.alerts.find_one({"user_id": "tz_user", "task_id": 9001})
    assert alert is not None and alert["kind"] == "overdue"

    # Scheduler lease: first acquisition succeeds, immediate second fails while lease is valid
    assert await _try_acquire_scheduler_lease(mongo_db_manager, lease_seconds=60) is True
    assert await _try_acquire_scheduler_lease(mongo_db_manager, lease_seconds=60) is False

    # Migration conflict detection (drop unique indexes temporarily in a separate DB or simulate task collision before index)
    await mongo_db_manager.tasks.drop_index("uq_tasks_user_task_key")
    await mongo_db_manager.tasks.insert_many(
        [
            {"id": 55, "title": "Int 55", "user_id": "dup_owner"},
            {"id": "55", "title": "Str 55", "user_id": "dup_owner"},
        ]
    )
    report = await run_migration(mongo_db_manager, dry_run=True)
    assert report.has_conflicts is True
    assert any(c["task_key"] == "55" for c in report.duplicate_task_keys)


@pytest.mark.integration
def test_websocket_bearer_header_oversized_message_and_broken_socket_cleanup(
    sync_client: TestClient,
    fake_email_service: FakeEmailService,
) -> None:
    if sync_client.get("/readyz").status_code != 200:
        pytest.skip("Local MongoDB instance is not available.")

    reg = sync_client.post(
        "/register",
        json={"username": "ws_native", "email": "wsn@example.com", "password": "Password123!"},
    )
    assert reg.status_code == 201
    tok = fake_email_service.sent[-1].extract_token()
    assert tok
    assert sync_client.post("/auth/verify-email", json={"token": tok}).status_code == 200

    access_token = sync_client.post(
        "/login", data={"username": "ws_native", "password": "Password123!"}
    ).json()["access_token"]
    headers = {"Authorization": f"Bearer {access_token}"}

    # Invalid bearer token rejected
    with pytest.raises(WebSocketDisconnect) as bad_exc:
        with sync_client.websocket_connect(
            "/ws/notifications/ws_native", headers={"Authorization": "Bearer invalid.jwt.token"}
        ):
            pass
    assert bad_exc.value.code == 1008

    # Valid native Authorization header connects, oversized message closes with 1009
    with sync_client.websocket_connect("/ws/notifications/ws_native", headers=headers) as ws:
        ws.send_text("x" * 5000)
        with pytest.raises(WebSocketDisconnect) as big_exc:
            ws.receive_text()
        assert big_exc.value.code == 1009

    # Inject a broken WebSocket into manager -> HTTP task update still succeeds and cleans up broken socket
    class BrokenWS:
        async def send_text(self, message: str) -> None:
            raise RuntimeError("socket closed")

    sync_client.app.state.ws_manager.active_connections.setdefault("ws_native", []).append(BrokenWS())
    sync_client.post("/api/v1/tasks", json={"id": 9191, "title": "Resilient"}, headers=headers)
    upd = sync_client.put("/api/v1/tasks/9191", json={"status": "done"}, headers=headers)
    assert upd.status_code == 200
    assert "ws_native" not in sync_client.app.state.ws_manager.active_connections

    # Logout closes active sockets
    t = sync_client.post("/api/v1/alerts/ws-ticket", headers=headers).json()["ticket"]
    with sync_client.websocket_connect(f"/ws/notifications/ws_native?ticket={t}") as ws_live:
        assert sync_client.post("/auth/logout", json={}, headers=headers).status_code == 200
        with pytest.raises(WebSocketDisconnect):
            ws_live.receive_text()

    # Active-traffic periodic revalidation detects DB session revocation even during continuous ping traffic
    login2 = sync_client.post(
        "/login", data={"username": "ws_native", "password": "Password123!"}
    ).json()
    headers2 = {"Authorization": f"Bearer {login2['access_token']}"}
    t_active = sync_client.post("/api/v1/alerts/ws-ticket", headers=headers2).json()["ticket"]

    orig_recheck = sync_client.app.state.settings.ws_session_recheck_seconds
    sync_client.app.state.settings.ws_session_recheck_seconds = 0.05
    try:
        with sync_client.websocket_connect(f"/ws/notifications/ws_native?ticket={t_active}") as ws_act:
            ws_act.send_text("ping")
            assert ws_act.receive_text() == "pong"

            sync_client.portal.call(
                lambda: sync_client.app.state.db_manager.sessions.update_many(
                    {"username": "ws_native", "revoked_at": None},
                    {
                        "$set": {
                            "revoked_at": datetime.now(timezone.utc),
                            "revoked_reason": "admin_revoke_test",
                        }
                    },
                )
            )
            time.sleep(0.08)
            ws_act.send_text("ping")
            with pytest.raises(WebSocketDisconnect) as active_exc:
                ws_act.receive_text()
            assert active_exc.value.code == 4001
    finally:
        sync_client.app.state.settings.ws_session_recheck_seconds = orig_recheck
