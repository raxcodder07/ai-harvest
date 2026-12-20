"""Unit & integration tests for Milestone 2: Intelligence, Tasks, Policy, Verifier, Events."""

from __future__ import annotations

from collections.abc import AsyncGenerator
from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient

from backend.api.main import create_app
from backend.config import Settings
from backend.core.intelligence.classifier import classify_instruction
from backend.core.verification.verifier import (
    verify_citations,
    verify_exit_zero,
    verify_file_exists,
)
from backend.security.policy import PolicyEngine


def test_classifier_distinguishes_question_vs_tools() -> None:
    q = classify_instruction("What is FastAPI and how does async work?")
    assert q.task_class == "A"
    assert q.needs_tools is False

    dev = classify_instruction("Build a REST API in Python with unit tests")
    assert dev.task_class == "D"
    assert dev.requires_coding is True
    assert len(dev.plan) >= 4

    res = classify_instruction("Investigate this company and find its actual business premises")
    assert res.task_class == "B"
    assert res.requires_research is True

    term = classify_instruction("Run command pytest -v in the terminal")
    assert term.task_class == "F"


def test_policy_engine_privacy_and_non_overridable_gates() -> None:
    pe = PolicyEngine()
    # Hard privacy firewall
    blocked = pe.evaluate(
        execution_mode="autonomous",
        privacy_policy="local_only",
        action="provider.generate",
        risk_level="low",
        side_effect_class="read_only",
        is_external_egress=True,
    )
    assert blocked.outcome == "deny"

    # Non-overridable destructive action even in autonomous mode
    crit = pe.evaluate(
        execution_mode="autonomous",
        privacy_policy="cloud_allowed",
        action="fs.destructive_delete",
        risk_level="high",
        side_effect_class="destructive",
    )
    assert crit.outcome == "require_approval"
    assert crit.risk_level == "critical"


def test_independent_verifiers(tmp_path: Path) -> None:
    f = tmp_path / "sample.txt"
    f.write_text("hello ai harvest", encoding="utf-8")
    assert verify_file_exists(str(f), expected_substring="harvest").passed is True
    assert verify_file_exists(str(f), expected_substring="missing").passed is False
    assert verify_file_exists(str(tmp_path / "nope.txt")).passed is False
    assert verify_exit_zero("pytest", 0).passed is True
    assert verify_exit_zero("pytest", 1).passed is False
    assert verify_citations([{"url": "https://example.com"}]).passed is True
    assert verify_citations([{"url": "not-a-url"}]).passed is False


@pytest.fixture
async def m2_client(tmp_path: Path) -> AsyncGenerator[tuple[AsyncClient, object], None]:
    db_file = tmp_path / "m2.db"
    settings = Settings(
        ai_harvest_env="testing",
        ai_harvest_profile="lite",
        database_url=f"sqlite+aiosqlite:///{db_file}",
    )
    settings.resolve_secrets()
    app = create_app(settings=settings, init_db_on_startup=True)
    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac,
    ):
        yield ac, app


async def test_tasks_lifecycle_idempotency_approvals_and_recovery(
    m2_client: tuple[AsyncClient, object],
) -> None:
    client, app = m2_client
    reg = (
        await client.post(
            "/api/v1/auth/register",
            json={
                "email": "m2@example.com",
                "display_name": "M2 User",
                "password": "StrongPassword!123",
            },
        )
    ).json()
    headers = {"Authorization": f"Bearer {reg['access_token']}"}
    ws_id = reg["default_workspace"]["id"]

    # Classify preview
    cls_res = await client.post(
        "/api/v1/intelligence/classify",
        headers=headers,
        json={"instruction": "Build a secure Python FastAPI endpoint and run tests"},
    )
    assert cls_res.status_code == 200
    assert cls_res.json()["task_class"] == "D"

    # Idempotent task creation
    t1 = await client.post(
        "/api/v1/tasks",
        headers=headers,
        json={
            "workspace_id": ws_id,
            "objective": "Build a secure Python FastAPI endpoint and run tests",
            "idempotency_key": "idem-123",
        },
    )
    t2 = await client.post(
        "/api/v1/tasks",
        headers=headers,
        json={
            "workspace_id": ws_id,
            "objective": "Build a secure Python FastAPI endpoint and run tests",
            "idempotency_key": "idem-123",
        },
    )
    assert t1.status_code == 201
    assert t1.json()["id"] == t2.json()["id"]
    task_id = t1.json()["id"]
    assert len(t1.json()["steps"]) >= 4

    # Cancel task
    cancelled = await client.post(f"/api/v1/tasks/{task_id}/cancel", headers=headers)
    assert cancelled.status_code == 200
    assert cancelled.json()["state"] == "CANCELLED"

    # Create a RUNNING task and verify startup recovery marks it INTERRUPTED
    t3 = (
        await client.post(
            "/api/v1/tasks",
            headers=headers,
            json={"workspace_id": ws_id, "objective": "Research company premises"},
        )
    ).json()
    async with app.state.db_manager.sessionmaker() as db:  # type: ignore[attr-defined]
        from sqlalchemy import select

        from backend.models import Task

        row = (await db.execute(select(Task).where(Task.id == t3["id"]))).scalar_one()
        await app.state.task_manager.transition(db, row, "RUNNING")  # type: ignore[attr-defined]
        await db.commit()

    async with app.state.db_manager.sessionmaker() as db:  # type: ignore[attr-defined]
        recovered = await app.state.task_manager.recover_interrupted_on_startup(db)  # type: ignore[attr-defined]
        await db.commit()
    assert t3["id"] in recovered

    fetched = (await client.get(f"/api/v1/tasks/{t3['id']}", headers=headers)).json()
    assert fetched["state"] == "INTERRUPTED"

    # Approval queue decision flow
    async with app.state.db_manager.sessionmaker() as db:  # type: ignore[attr-defined]
        dec = await app.state.policy_engine.check_and_record(  # type: ignore[attr-defined]
            db,
            workspace_id=ws_id,
            actor_type="agent",
            actor_id="terminal",
            execution_mode="approval_required",
            privacy_policy="cloud_allowed",
            action="terminal.exec",
            resource="pip install foo",
            risk_level="medium",
            side_effect_class="non_idempotent",
            task_id=t3["id"],
        )
        await db.commit()
    assert dec.outcome == "require_approval"
    assert dec.approval_id is not None

    approvals = (
        await client.get(f"/api/v1/approvals?workspace_id={ws_id}", headers=headers)
    ).json()
    assert len(approvals) == 1
    assert approvals[0]["status"] == "pending"

    resolved = await client.post(
        f"/api/v1/approvals/{dec.approval_id}/decision",
        headers=headers,
        json={"decision": "approve_once", "note": "Verified safe"},
    )
    assert resolved.status_code == 200
    assert resolved.json()["status"] == "approved"
