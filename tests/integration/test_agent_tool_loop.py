"""Tests for policy-gated agent tool calling (terminal, browser, approvals)."""

from __future__ import annotations

from collections.abc import AsyncGenerator
from pathlib import Path

import pytest

from backend.browser.engine import BrowserEngine
from backend.config import Settings
from backend.core.events import EventBus
from backend.core.model_router.router import (
    ModelCandidate,
    ModelRouter,
    RoutingDecision,
)
from backend.core.orchestration.agent_loop import parse_tool_call, run_agent_tool_loop
from backend.db import DatabaseManager
from backend.models import Organization, User, Workspace
from backend.providers.base import (
    ModelDescriptor,
    ModelProvider,
    NormalizedMessage,
    NormalizedRequest,
    NormalizedResponse,
)
from backend.security.auth import hash_password
from backend.security.policy import PolicyEngine
from backend.terminal.engine import TerminalEngine


def test_parse_tool_call_handles_raw_and_fenced_json() -> None:
    raw = '{"tool": "terminal.exec", "args": {"command": "uname -r"}}'
    assert parse_tool_call(raw) == ("terminal.exec", {"command": "uname -r"})

    fenced = '```json\n{"tool": "browser.navigate", "args": {"url": "https://example.com"}}\n```'
    assert parse_tool_call(fenced) == ("browser.navigate", {"url": "https://example.com"})

    assert parse_tool_call("Hello, how can I help?") is None
    assert parse_tool_call('{"tool": "evil.exec", "args": {}}') is None


class _ScriptedProvider(ModelProvider):
    def __init__(self, replies: list[str]) -> None:
        super().__init__(provider_type="stub", base_url="http://stub")
        self._replies = list(replies)

    async def test_connection(self) -> tuple[bool, str]:
        return True, "ok"

    async def discover_models(self) -> list[ModelDescriptor]:
        return []

    async def generate(self, request: NormalizedRequest) -> NormalizedResponse:
        text = self._replies.pop(0) if self._replies else "done"
        return NormalizedResponse(content=text, model_key=request.model_key, latency_ms=5)


@pytest.fixture
async def loop_env(tmp_path: Path) -> AsyncGenerator[tuple[DatabaseManager, Workspace], None]:
    settings = Settings(
        ai_harvest_env="testing",
        database_url=f"sqlite+aiosqlite:///{tmp_path / 'loop.db'}",
        ai_harvest_workspace_root=str(tmp_path / "ws"),
    )
    settings.resolve_secrets()
    dbm = DatabaseManager(settings)
    await dbm.init_schema()
    async with dbm.sessionmaker() as db:
        org = Organization(name="Org", slug="org-1")
        db.add(org)
        await db.flush()
        u = User(
            email="loop@example.com", display_name="L", password_hash=hash_password("pw123456")
        )
        db.add(u)
        await db.flush()
        ws = Workspace(
            organization_id=org.id,
            name="WS",
            slug="ws",
            execution_mode="developer",
            privacy_policy="cloud_allowed",
        )
        db.add(ws)
        await db.commit()
        await db.refresh(ws)
    yield dbm, ws
    await dbm.dispose()


async def test_agent_loop_executes_real_terminal_and_gates_sudo(
    loop_env: tuple[DatabaseManager, Workspace], tmp_path: Path
) -> None:
    dbm, ws = loop_env
    cand = ModelCandidate(
        provider_id="p1",
        provider_name="stub",
        provider_type="stub",
        locality="cloud",
        model_id="m1",
        model_key="m1",
        display_name="m1",
        privacy_tier="cloud_standard",
        context_window=8192,
        modalities_in=["text"],
        supports_tools=True,
        supports_streaming=False,
        is_reasoning=False,
        is_coding=True,
        cost_input_per_1m=0.0,
        cost_output_per_1m=0.0,
        estimated_ram_mib=None,
        health_status="healthy",
    )
    decision = RoutingDecision(cand, [], [], "test", "auto")
    term = TerminalEngine(str(tmp_path / "ws"))
    browser = BrowserEngine(Settings(ai_harvest_env="testing"))
    policy = PolicyEngine()
    eb = EventBus()

    # 1. Safe terminal execution flows back into LLM synthesis
    async with dbm.sessionmaker() as db:
        resp, _used, _fb, trace, pending = await run_agent_tool_loop(
            db=db,
            workspace=ws,
            actor_id="developer",
            model_router=ModelRouter(),
            decision=decision,
            adapters={
                "p1": _ScriptedProvider(
                    [
                        '{"tool": "terminal.exec", "args": {"command": "echo REAL_LOOP_OK"}}',
                        "Verified stdout: REAL_LOOP_OK",
                    ]
                )
            },
            messages=[NormalizedMessage(role="user", content="Run echo REAL_LOOP_OK")],
            policy=policy,
            event_bus=eb,
            terminal_engine=term,
            browser_engine=browser,
        )
        await db.commit()
    assert len(trace) == 1
    assert trace[0]["status"] == "ok"
    assert "REAL_LOOP_OK" in trace[0]["data"]["stdout"]
    assert pending == []
    assert "REAL_LOOP_OK" in resp.content

    # 2. Destructive / privileged command pauses for approval & does NOT run
    async with dbm.sessionmaker() as db:
        resp2, _u2, _fb2, trace2, pending2 = await run_agent_tool_loop(
            db=db,
            workspace=ws,
            actor_id="terminal",
            model_router=ModelRouter(),
            decision=decision,
            adapters={
                "p1": _ScriptedProvider(
                    ['{"tool": "terminal.exec", "args": {"command": "sudo rm -rf /tmp/fake"}}']
                )
            },
            messages=[NormalizedMessage(role="user", content="Delete /tmp/fake")],
            policy=policy,
            event_bus=eb,
            terminal_engine=term,
            browser_engine=browser,
        )
        await db.commit()
    assert trace2[0]["status"] == "approval_required"
    assert len(pending2) == 1
    assert "approval" in resp2.content.lower()
