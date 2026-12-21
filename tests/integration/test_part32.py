"""Tests for Part 32: shared tools, CLI backend detection, unified diff, and visual browser API."""

from __future__ import annotations

from collections.abc import AsyncGenerator
from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient

from backend.api.main import create_app
from backend.browser.engine import BrowserEngine
from backend.config import Settings
from backend.core.events import EventBus
from backend.db import DatabaseManager
from backend.models import Organization, Workspace
from backend.security.policy import PolicyEngine
from backend.terminal.engine import TerminalEngine
from backend.tools.agent_tools import execute_agent_tool
from backend.tools.registry import SHARED_TOOLS


def test_shared_tools_catalog_complete() -> None:
    for name in (
        "terminal.exec",
        "fs.list",
        "fs.read",
        "fs.write",
        "git.status",
        "git.diff",
        "browser.navigate",
        "knowledge.fetch",
        "memory.search",
        "memory.store",
    ):
        assert name in SHARED_TOOLS


@pytest.fixture
async def p32_client(tmp_path: Path) -> AsyncGenerator[AsyncClient, None]:
    settings = Settings(
        ai_harvest_env="testing",
        ai_harvest_profile="lite",
        database_url=f"sqlite+aiosqlite:///{tmp_path / 'p32.db'}",
        ai_harvest_workspace_root=str(tmp_path / "ws"),
    )
    settings.resolve_secrets()
    app = create_app(settings=settings, init_db_on_startup=True)
    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac,
    ):
        yield ac


async def test_tools_cli_agents_and_unified_diff(p32_client: AsyncClient) -> None:
    reg = (
        await p32_client.post(
            "/api/v1/auth/register",
            json={
                "email": "p32@example.com",
                "display_name": "P32",
                "password": "StrongPassword!123",
            },
        )
    ).json()
    h = {"Authorization": f"Bearer {reg['access_token']}"}
    ws = reg["default_workspace"]["id"]

    tools = (await p32_client.get("/api/v1/tools", headers=h)).json()
    assert len(tools) >= 10

    cli = (await p32_client.get("/api/v1/cli-agents", headers=h)).json()
    assert {c["id"] for c in cli} >= {"claude", "opencode", "codex", "gemini", "aider"}

    proj = (
        await p32_client.post(
            "/api/v1/projects", headers=h, json={"workspace_id": ws, "name": "Diff Demo"}
        )
    ).json()
    await p32_client.post(
        f"/api/v1/projects/{proj['id']}/files",
        headers=h,
        json={"rel_path": "app.py", "content": "x = 1\n"},
    )
    await p32_client.post(
        f"/api/v1/projects/{proj['id']}/files",
        headers=h,
        json={"rel_path": "app.py", "content": "x = 2\n"},
    )
    diff = (
        await p32_client.get(f"/api/v1/projects/{proj['id']}/diff?rel_path=app.py", headers=h)
    ).json()
    assert diff["has_backup"] is True
    assert "-x = 1" in diff["diff"]
    assert "+x = 2" in diff["diff"]


async def test_fs_and_memory_store_agent_tools(tmp_path: Path) -> None:
    settings = Settings(
        ai_harvest_env="testing",
        database_url=f"sqlite+aiosqlite:///{tmp_path / 'fs_t.db'}",
        ai_harvest_workspace_root=str(tmp_path / "ws"),
    )
    settings.resolve_secrets()
    dbm = DatabaseManager(settings)
    await dbm.init_schema()
    async with dbm.sessionmaker() as db:
        org = Organization(name="O", slug="o-p32")
        db.add(org)
        await db.flush()
        ws = Workspace(
            organization_id=org.id,
            name="W",
            slug="w-p32",
            execution_mode="developer",
            privacy_policy="cloud_allowed",
        )
        db.add(ws)
        await db.commit()
        await db.refresh(ws)

        term = TerminalEngine(str(tmp_path / "ws"))
        browser = BrowserEngine(settings)
        policy = PolicyEngine()
        eb = EventBus()

        w_out = await execute_agent_tool(
            db=db,
            workspace=ws,
            actor_id="developer",
            tool_name="fs.write",
            args={"path": "hello.txt", "content": "part32"},
            policy=policy,
            event_bus=eb,
            terminal_engine=term,
            browser_engine=browser,
        )
        assert w_out.status == "ok"

        r_out = await execute_agent_tool(
            db=db,
            workspace=ws,
            actor_id="developer",
            tool_name="fs.read",
            args={"path": "hello.txt"},
            policy=policy,
            event_bus=eb,
            terminal_engine=term,
            browser_engine=browser,
        )
        assert r_out.status == "ok"
        assert r_out.data["content"] == "part32"

        l_out = await execute_agent_tool(
            db=db,
            workspace=ws,
            actor_id="developer",
            tool_name="fs.list",
            args={},
            policy=policy,
            event_bus=eb,
            terminal_engine=term,
            browser_engine=browser,
        )
        assert "hello.txt" in l_out.data["files"]

        m_out = await execute_agent_tool(
            db=db,
            workspace=ws,
            actor_id="knowledge",
            tool_name="memory.store",
            args={"content": "remember part32"},
            policy=policy,
            event_bus=eb,
            terminal_engine=term,
            browser_engine=browser,
        )
        assert m_out.status == "ok"
        await db.commit()
    await dbm.dispose()
