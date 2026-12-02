from __future__ import annotations

import asyncio

import httpx
import pytest
from pymongo.errors import PyMongoError

from core.database import DatabaseManager
from tests.conftest import FakeEmailService, register_and_verify_user


@pytest.mark.integration
async def test_tasks_projects_milestones_crud_validation_and_isolation(
    client: httpx.AsyncClient,
    fake_email_service: FakeEmailService,
    mongo_db_manager: DatabaseManager,
) -> None:
    alice = await register_and_verify_user(
        client, fake_email_service, username="alice_t", email="alice_t@example.com"
    )
    bob = await register_and_verify_user(
        client, fake_email_service, username="bob_t", email="bob_t@example.com"
    )

    # Create project
    p_res = await client.post(
        "/api/v1/projects",
        json={
            "name": "Alpha",
            "category": "Startup",
            "description": "Core app",
            "priority": "High",
            "status": "In Progress",
        },
        headers=alice["headers"],
    )
    assert p_res.status_code == 201
    proj_id = p_res.json()["id"]

    # Retrieve single project (own succeeds, Bob gets 404, invalid ObjectId gets 400)
    assert (await client.get(f"/api/v1/projects/{proj_id}", headers=alice["headers"])).status_code == 200
    assert (await client.get(f"/api/v1/projects/{proj_id}", headers=bob["headers"])).status_code == 404
    assert (await client.get("/api/v1/projects/not-an-oid", headers=alice["headers"])).status_code == 400

    # Milestones: Bob cannot create, list, update, or delete Alice's milestones
    bob_ms_create = await client.post(
        "/api/v1/milestones",
        json={"name": "Hack", "project_id": proj_id},
        headers=bob["headers"],
    )
    assert bob_ms_create.status_code == 404

    ms1_res = await client.post(
        "/api/v1/milestones",
        json={"name": "Phase 1", "project_id": proj_id, "due_date": "2026-12-15"},
        headers=alice["headers"],
    )
    assert ms1_res.status_code == 201
    ms1_id = ms1_res.json()["id"]

    assert (await client.get("/api/v1/milestones", headers=bob["headers"])).json() == []
    assert (
        await client.get(f"/api/v1/milestones?project_id={proj_id}", headers=bob["headers"])
    ).status_code == 404

    # Milestone update preserves omitted fields
    ms_upd = await client.put(
        f"/api/v1/milestones/{ms1_id}",
        json={"status": "In Progress"},
        headers=alice["headers"],
    )
    assert ms_upd.status_code == 200
    assert ms_upd.json()["name"] == "Phase 1"
    assert ms_upd.json()["due_date"] == "2026-12-15"
    assert ms_upd.json()["status"] == "In Progress"

    # Tasks: support both integer and string IDs, reject invalid statuses/dates/cross-user refs
    bad_task = await client.post(
        "/api/v1/tasks",
        json={"id": 100, "title": "Bad", "due_date": "2026-02-30"},
        headers=alice["headers"],
    )
    assert bad_task.status_code == 422

    # Milestone without project rejected
    no_proj_ms = await client.post(
        "/api/v1/tasks",
        json={"id": 101, "title": "Orphan ms", "milestone_id": ms1_id},
        headers=alice["headers"],
    )
    assert no_proj_ms.status_code == 400

    # Bob cannot create task inside Alice's project
    cross_task = await client.post(
        "/api/v1/tasks",
        json={"id": 102, "title": "Hijack", "project_id": proj_id},
        headers=bob["headers"],
    )
    assert cross_task.status_code == 404

    # Create int-ID task with milestone and string-ID task (Flutter "inprogress" normalized to "in-progress")
    t_int = await client.post(
        "/api/v1/tasks",
        json={
            "id": 1733000000001,
            "title": "Build API",
            "description": "Original mobile description",
            "status": "inprogress",
            "priority": "high",
            "due_date": "2026-12-20",
            "project_id": proj_id,
            "milestone_id": ms1_id,
            "category": "Backend",
            "order": 1,
        },
        headers=alice["headers"],
    )
    assert t_int.status_code == 201
    assert isinstance(t_int.json()["id"], int)
    assert t_int.json()["status"] == "in-progress"
    assert t_int.json()["milestone_id"] == ms1_id

    t_str = await client.post(
        "/api/v1/tasks",
        json={
            "id": "custom-str-task-1",
            "title": "Write Docs",
            "status": "done",
            "priority": "low",
            "project_id": proj_id,
            "category": "Backend",
            "order": 2,
        },
        headers=alice["headers"],
    )
    assert t_str.status_code == 201
    assert t_str.json()["id"] == "custom-str-task-1"

    # Concurrent duplicate task ID creation: one 201, one 409
    c1, c2 = await asyncio.gather(
        client.post(
            "/api/v1/tasks",
            json={"id": 999888777, "title": "Race Task"},
            headers=alice["headers"],
        ),
        client.post(
            "/api/v1/tasks",
            json={"id": 999888777, "title": "Race Task"},
            headers=alice["headers"],
        ),
    )
    assert sorted([c1.status_code, c2.status_code]) == [201, 409]

    # Flutter-style PUT omitting milestone_id MUST preserve existing milestone_id and created_at
    original_created_at = t_int.json()["created_at"]
    flutter_put = await client.put(
        "/api/v1/tasks/1733000000001",
        json={
            "id": 1733000000001,
            "title": "Build API v2",
            "status": "inprogress",
            "priority": "high",
            "due_date": "2026-12-20",
            "project_id": proj_id,
            "category": "Backend",
            "order": 5,
            "assignee_id": None,
            "description": "Updated mobile description",
        },
        headers=alice["headers"],
    )
    assert flutter_put.status_code == 200
    assert flutter_put.json()["milestone_id"] == ms1_id
    assert flutter_put.json()["created_at"] == original_created_at
    assert flutter_put.json()["order"] == 5
    assert flutter_put.json()["description"] == "Updated mobile description"

    # String-ID task update and reorder endpoint
    reorder_res = await client.put(
        "/api/v1/tasks/reorder",
        json={
            "items": [
                {"id": 1733000000001, "order": 0, "status": "todo"},
                {"id": "custom-str-task-1", "order": 1, "status": "done"},
            ]
        },
        headers=alice["headers"],
    )
    assert reorder_res.status_code == 200
    assert [x["id"] for x in reorder_res.json()] == [1733000000001, "custom-str-task-1"]

    # Project progress aggregation
    prog = await client.get(f"/api/v1/tasks/progress/{proj_id}", headers=alice["headers"])
    assert prog.status_code == 200
    assert prog.json() == [{"_id": "Backend", "total": 2, "completed": 1}]
    assert (
        await client.get(f"/api/v1/tasks/progress/{proj_id}", headers=bob["headers"])
    ).status_code == 404

    # Deleting milestone detaches milestone_id while preserving task
    del_ms = await client.delete(f"/api/v1/milestones/{ms1_id}", headers=alice["headers"])
    assert del_ms.status_code == 200
    task_after_ms_del = await client.get("/api/v1/tasks/1733000000001", headers=alice["headers"])
    assert task_after_ms_del.status_code == 200
    assert task_after_ms_del.json()["milestone_id"] is None

    # Activity isolation
    alice_act = await client.get(f"/api/v1/activity?project_id={proj_id}", headers=alice["headers"])
    assert alice_act.status_code == 200
    assert len(alice_act.json()) >= 3
    assert (
        await client.get(f"/api/v1/activity?project_id={proj_id}", headers=bob["headers"])
    ).status_code == 404

    # Delete string-ID task
    assert (
        await client.delete("/api/v1/tasks/custom-str-task-1", headers=alice["headers"])
    ).status_code == 200


@pytest.mark.integration
async def test_failed_activity_insert_does_not_fail_committed_task(
    client: httpx.AsyncClient,
    fake_email_service: FakeEmailService,
    mongo_db_manager: DatabaseManager,
    monkeypatch,
) -> None:
    alice = await register_and_verify_user(
        client, fake_email_service, username="act_user", email="act_user@example.com"
    )
    proj = (await client.post("/api/v1/projects", json={"name": "P1"}, headers=alice["headers"])).json()

    async def failing_insert(*args, **kwargs):
        raise PyMongoError("simulated activity insert failure")

    monkeypatch.setattr(mongo_db_manager.activity_logs, "insert_one", failing_insert)

    t_res = await client.post(
        "/api/v1/tasks",
        json={"id": 555666, "title": "Committed Despite Activity Error", "project_id": proj["id"]},
        headers=alice["headers"],
    )
    assert t_res.status_code == 201
    assert (await client.get("/api/v1/tasks/555666", headers=alice["headers"])).status_code == 200


@pytest.mark.integration
async def test_project_deletion_consistency_and_rollback(
    client: httpx.AsyncClient,
    fake_email_service: FakeEmailService,
    mongo_db_manager: DatabaseManager,
    monkeypatch,
) -> None:
    alice = await register_and_verify_user(
        client, fake_email_service, username="proj_owner", email="proj_owner@example.com"
    )
    bob = await register_and_verify_user(
        client, fake_email_service, username="proj_other", email="proj_other@example.com"
    )

    proj = (
        await client.post("/api/v1/projects", json={"name": "Full Cleanup"}, headers=alice["headers"])
    ).json()
    pid = proj["id"]
    ms = (
        await client.post(
            "/api/v1/milestones", json={"name": "M1", "project_id": pid}, headers=alice["headers"]
        )
    ).json()
    await client.post(
        "/api/v1/tasks",
        json={
            "id": 777111,
            "title": "Overdue Task",
            "due_date": "2020-01-01",
            "project_id": pid,
            "milestone_id": ms["id"],
        },
        headers=alice["headers"],
    )

    # Bob cannot delete Alice's project
    assert (await client.delete(f"/api/v1/projects/{pid}", headers=bob["headers"])).status_code == 404

    # Simulate failure during dependent task cleanup on standalone MongoDB -> rolls back project!
    if not await mongo_db_manager.supports_transactions():
        orig_delete_many = mongo_db_manager.tasks.delete_many

        async def fail_task_delete(*args, **kwargs):
            raise PyMongoError("simulated task delete failure")

        monkeypatch.setattr(mongo_db_manager.tasks, "delete_many", fail_task_delete)
        fail_del = await client.delete(f"/api/v1/projects/{pid}", headers=alice["headers"])
        assert fail_del.status_code == 503
        # Project was restored cleanly
        assert (await client.get(f"/api/v1/projects/{pid}", headers=alice["headers"])).status_code == 200
        monkeypatch.setattr(mongo_db_manager.tasks, "delete_many", orig_delete_many)

    # Normal delete removes project, tasks, milestones, alerts, and preserves activity audit history
    ok_del = await client.delete(f"/api/v1/projects/{pid}", headers=alice["headers"])
    assert ok_del.status_code == 200
    assert (await client.get(f"/api/v1/projects/{pid}", headers=alice["headers"])).status_code == 404
    assert (await client.get("/api/v1/tasks/777111", headers=alice["headers"])).status_code == 404
    assert await mongo_db_manager.milestones.count_documents({"project_id": pid}) == 0
    assert (
        await mongo_db_manager.alerts.count_documents({"user_id": "proj_owner", "task_key": "777111"})
        == 0
    )
    act = await client.get("/api/v1/activity", headers=alice["headers"])
    assert any(a["action"] == "Project Deleted" for a in act.json())
