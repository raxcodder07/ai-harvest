"""Bounded agentic ReAct tool-calling loop compatible with every AI HARVEST provider."""

from __future__ import annotations

import json
import re
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from backend.browser.engine import BrowserEngine
from backend.core.events import EventBus
from backend.core.model_router.router import ModelCandidate, ModelRouter, RoutingDecision
from backend.models import Workspace
from backend.providers.base import (
    ModelProvider,
    NormalizedMessage,
    NormalizedRequest,
    NormalizedResponse,
)
from backend.security.policy import PolicyEngine
from backend.terminal.engine import TerminalEngine
from backend.tools.agent_tools import execute_agent_tool

_JSON_BLOCK_RE = re.compile(r"\{[\s\S]*\"tool\"\s*:\s*\"[^\"]+\"[\s\S]*\}")
_ALLOWED_TOOLS = frozenset(
    {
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
    }
)


def parse_tool_call(text: str) -> tuple[str, dict[str, Any]] | None:
    """Extract a valid tool-call JSON object from model output, if present."""
    stripped = text.strip()
    if stripped.startswith("```"):
        stripped = re.sub(r"^```[a-zA-Z]*\s*", "", stripped)
        stripped = re.sub(r"\s*```$", "", stripped).strip()

    candidates = [stripped]
    match = _JSON_BLOCK_RE.search(stripped)
    if match:
        candidates.append(match.group(0))

    for cand in candidates:
        try:
            obj = json.loads(cand)
        except json.JSONDecodeError:
            continue
        if isinstance(obj, dict) and obj.get("tool") in _ALLOWED_TOOLS:
            args = obj.get("args")
            if isinstance(args, dict):
                return str(obj["tool"]), args
    return None


async def run_agent_tool_loop(
    *,
    db: AsyncSession,
    workspace: Workspace,
    actor_id: str,
    model_router: ModelRouter,
    decision: RoutingDecision,
    adapters: dict[str, ModelProvider],
    messages: list[NormalizedMessage],
    policy: PolicyEngine,
    event_bus: EventBus,
    terminal_engine: TerminalEngine,
    browser_engine: BrowserEngine,
    temperature: float = 0.2,
    max_tokens: int = 1024,
    max_steps: int = 4,
    task_id: str | None = None,
    step_id: str | None = None,
) -> tuple[NormalizedResponse, ModelCandidate, bool, list[dict[str, Any]], list[dict[str, Any]]]:
    """Run model -> optional tool call -> real execution -> observe -> final answer."""
    working_messages = list(messages)
    tool_trace: list[dict[str, Any]] = []
    pending_approvals: list[dict[str, Any]] = []
    total_in = 0
    total_out = 0
    total_latency = 0
    last_used = decision.selected
    any_fallback = False

    for _step in range(max_steps):
        # Ensure reasoning/thinking models have enough tokens to finish thinking AND emit JSON
        step_max_tokens = max(max_tokens, 1536)
        resp, used, used_fb, _attempts = await model_router.execute_with_fallback(
            decision,
            NormalizedRequest(
                model_key=decision.selected.model_key,
                messages=working_messages,
                temperature=temperature,
                max_tokens=step_max_tokens,
            ),
            adapters,
        )
        total_in += resp.input_tokens
        total_out += resp.output_tokens
        total_latency += resp.latency_ms
        last_used = used
        any_fallback = any_fallback or used_fb

        parsed = parse_tool_call(resp.content)
        if parsed is None:
            return (
                NormalizedResponse(
                    content=resp.content,
                    model_key=used.model_key,
                    input_tokens=total_in,
                    output_tokens=total_out,
                    latency_ms=total_latency,
                    finish_reason=resp.finish_reason,
                ),
                last_used,
                any_fallback,
                tool_trace,
                pending_approvals,
            )

        tool_name, args = parsed
        outcome = await execute_agent_tool(
            db=db,
            workspace=workspace,
            actor_id=actor_id,
            tool_name=tool_name,
            args=args,
            policy=policy,
            event_bus=event_bus,
            terminal_engine=terminal_engine,
            browser_engine=browser_engine,
            task_id=task_id,
            step_id=step_id,
        )
        trace_entry = {
            "tool": outcome.tool,
            "args": outcome.args,
            "status": outcome.status,
            "summary": outcome.summary,
            "data": outcome.data,
            "approval_id": outcome.approval_id,
        }
        tool_trace.append(trace_entry)

        if outcome.status == "approval_required":
            pending_approvals.append(
                {
                    "approval_id": outcome.approval_id,
                    "tool": outcome.tool,
                    "args": outcome.args,
                    "summary": outcome.summary,
                }
            )
            return (
                NormalizedResponse(
                    content=(
                        f"Paused before executing `{outcome.tool}` because your workspace "
                        f"policy requires human approval.\n\n"
                        f"**Reason:** {outcome.summary}\n"
                        f"**Approval ID:** `{outcome.approval_id}`\n\n"
                        "Open **Tasks → Approval Queue** to approve or deny this action."
                    ),
                    model_key=used.model_key,
                    input_tokens=total_in,
                    output_tokens=total_out,
                    latency_ms=total_latency,
                    finish_reason="approval_required",
                ),
                last_used,
                any_fallback,
                tool_trace,
                pending_approvals,
            )

        # Feed real execution result back into the conversation for observation & synthesis
        # Strip large base64 image data before feeding JSON back to LLM (saves tokens & latency!)
        llm_data = {k: v for k, v in outcome.data.items() if k != "screenshot_data_url"}
        working_messages.append(NormalizedMessage(role="assistant", content=resp.content))
        working_messages.append(
            NormalizedMessage(
                role="user",
                content=(
                    f"TOOL_RESULT ({outcome.tool}, status={outcome.status}):\n"
                    f"{json.dumps(llm_data, ensure_ascii=False)[:4500]}\n\n"
                    "Now answer the user accurately based ONLY on this real tool result "
                    "(or call another tool if strictly necessary)."
                ),
            )
        )

    # Max tool steps reached — return factual summary
    return (
        NormalizedResponse(
            content=(
                f"Reached maximum tool execution steps ({max_steps}). "
                f"Last tool result: {tool_trace[-1]['summary'] if tool_trace else 'none'}."
            ),
            model_key=last_used.model_key,
            input_tokens=total_in,
            output_tokens=total_out,
            latency_ms=total_latency,
            finish_reason="max_steps",
        ),
        last_used,
        any_fallback,
        tool_trace,
        pending_approvals,
    )
