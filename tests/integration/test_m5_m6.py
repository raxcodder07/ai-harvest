"""Integration and security tests for Milestone 5 (13 agents & DAG) and Milestone 6 (Terminal)."""

from __future__ import annotations

from collections.abc import AsyncGenerator
from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient

from backend.agents.registry import AGENT_DEFINITIONS
from backend.api.main import create_app
from backend.config import Settings
from backend.terminal.engine import classify_command_risk, resolve_workspace_cwd


def test_all_13_agents_registered() -> None:
    assert len(AGENT_DEFINITIONS) == 13
    for role in (
        "master_orchestrator",
        "planner",
        "research",
        "developer",
        "code_review",
        "testing",
        "security",
        "browser",
        "terminal",
        "business",
        "document",
        "knowledge",
        "verification",
    ):
        assert role in AGENT_DEFINITIONS


def test_terminal_risk_classifier_and_jail(tmp_path: Path) -> None:
    assert classify_command_risk("echo hello").level == "low"
    assert classify_command_risk("mkdir sub").level == "medium"
    assert classify_command_risk("rm -rf /").level == "critical"
    assert classify_command_risk("sudo apt upgrade").level == "critical"
    assert classify_command_risk("cat ~/.ssh/id_rsa").level == "critical"

    safe = resolve_workspace_cwd(tmp_path, "ws-1", "src")
    assert tmp_path.resolve() in safe.parents
    with pytest.raises(ValueError, match="escapes workspace"):
        resolve_workspace_cwd(tmp_path, "ws-1", "../../etc")


@pytest.fixture
async def m56_client(tmp_path: Path) -> AsyncGenerator[AsyncClient, None]:
    db_file = tmp_path / "m56.db"
    settings = Settings(
        ai_harvest_env="testing",
        ai_harvest_profile="lite",
        database_url=f"sqlite+aiosqlite:///{db_file}",
        ai_harvest_workspace_root=str(tmp_path / "workspaces"),
    )
    settings.resolve_secrets()
    app = create_app(settings=settings, init_db_on_startup=True)
    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac,
    ):
        yield ac


async def test_dag_execution_and_terminal_sandbox(m56_client: AsyncClient) -> None:
    reg = (
        await m56_client.post(
            "/api/v1/auth/register",
            json={
                "email": "m56@example.com",
                "display_name": "Ops",
                "password": "StrongPassword!123",
            },
        )
    ).json()
    headers = {"Authorization": f"Bearer {reg['access_token']}"}
    ws_id = reg["default_workspace"]["id"]

    # List 13 agents via API
    agents = (await m56_client.get(f"/api/v1/agents?workspace_id={ws_id}", headers=headers)).json()
    assert len(agents) == 13

    # Create and execute multi-step task DAG (gracefully works with 0 providers configured)
    task = (
        await m56_client.post(
            "/api/v1/tasks",
            headers=headers,
            json={"workspace_id": ws_id, "objective": "Build an API endpoint and verify tests"},
        )
    ).json()
    executed = await m56_client.post(f"/api/v1/tasks/{task['id']}/execute", headers=headers)
    assert executed.status_code == 200
    assert executed.json()["state"] == "COMPLETED"
    assert len(executed.json()["result"]["completed_steps"]) >= 4

    # Safe read-only terminal command executes for real
    ok_cmd = await m56_client.post(
        "/api/v1/terminal/exec",
        headers=headers,
        json={"workspace_id": ws_id, "command": "echo AI_HARVEST_TERM_OK"},
    )
    assert ok_cmd.status_code == 200
    assert ok_cmd.json()["executed"] is True
    assert "AI_HARVEST_TERM_OK" in ok_cmd.json()["stdout"]
    assert ok_cmd.json()["exit_code"] == 0
    assert ok_cmd.json()["verified_exit_zero"] is True

    # Path escape blocked
    escape = await m56_client.post(
        "/api/v1/terminal/exec",
        headers=headers,
        json={"workspace_id": ws_id, "command": "pwd", "subdir": "../../.."},
    )
    assert escape.status_code == 400

    # Critical command requires explicit approval (never executes silently)
    crit = await m56_client.post(
        "/api/v1/terminal/exec",
        headers=headers,
        json={"workspace_id": ws_id, "command": "sudo rm -rf /tmp/fake_dir"},
    )
    assert crit.status_code == 200
    assert crit.json()["executed"] is False
    assert crit.json()["status"] == "approval_required"
    assert crit.json()["risk_level"] == "critical"
    assert crit.json()["approval_id"] is not None

    # Timeout cleans up runaway command
    to_res = await m56_client.post(
        "/api/v1/terminal/exec",
        headers=headers,
        json={"workspace_id": ws_id, "command": "sleep 5", "timeout_s": 1},
    )
    assert to_res.status_code == 200
    assert to_res.json()["timed_out"] is True
