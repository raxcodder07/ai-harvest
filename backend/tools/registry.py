"""Shared, standardized tool registry for all AI HARVEST agents and models."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class ToolDefinition:
    name: str
    category: str
    description: str
    risk_level: str
    side_effect_class: str
    parameters: dict[str, Any] = field(default_factory=dict)


SHARED_TOOLS: dict[str, ToolDefinition] = {
    "terminal.exec": ToolDefinition(
        name="terminal.exec",
        category="terminal",
        description="Execute a shell command inside the isolated workspace directory.",
        risk_level="dynamic",
        side_effect_class="dynamic",
        parameters={"command": "string (required)", "subdir": "string (optional)"},
    ),
    "fs.list": ToolDefinition(
        name="fs.list",
        category="filesystem",
        description="List files inside the isolated workspace directory.",
        risk_level="low",
        side_effect_class="read_only",
        parameters={"subdir": "string (optional)"},
    ),
    "fs.read": ToolDefinition(
        name="fs.read",
        category="filesystem",
        description="Read a text file inside the isolated workspace directory.",
        risk_level="low",
        side_effect_class="read_only",
        parameters={"path": "string (required, relative to workspace)"},
    ),
    "fs.write": ToolDefinition(
        name="fs.write",
        category="filesystem",
        description="Write a file inside the workspace with automatic backup before overwrite.",
        risk_level="medium",
        side_effect_class="idempotent_write",
        parameters={"path": "string (required)", "content": "string (required)"},
    ),
    "git.status": ToolDefinition(
        name="git.status",
        category="git",
        description="Inspect git status inside a workspace directory.",
        risk_level="low",
        side_effect_class="read_only",
        parameters={"subdir": "string (optional)"},
    ),
    "git.diff": ToolDefinition(
        name="git.diff",
        category="git",
        description="Inspect git diff inside a workspace directory.",
        risk_level="low",
        side_effect_class="read_only",
        parameters={"subdir": "string (optional)"},
    ),
    "browser.navigate": ToolDefinition(
        name="browser.navigate",
        category="browser",
        description="Open an HTTP(S) webpage in headless Playwright Chromium and extract content.",
        risk_level="low",
        side_effect_class="read_only",
        parameters={"url": "string (required)", "take_screenshot": "boolean (optional)"},
    ),
    "memory.search": ToolDefinition(
        name="memory.search",
        category="memory",
        description="Search workspace-scoped persistent memory by relevance.",
        risk_level="low",
        side_effect_class="read_only",
        parameters={"query": "string (required)"},
    ),
    "memory.store": ToolDefinition(
        name="memory.store",
        category="memory",
        description="Save a durable fact or note into workspace-scoped persistent memory.",
        risk_level="low",
        side_effect_class="idempotent_write",
        parameters={
            "content": "string (required)",
            "memory_type": "string (default: knowledge)",
        },
    ),
    "knowledge.fetch": ToolDefinition(
        name="knowledge.fetch",
        category="research",
        description="Fetch and extract clean text from an external URL with SSRF protection.",
        risk_level="low",
        side_effect_class="read_only",
        parameters={"url": "string (required)"},
    ),
}


def export_tool_catalog() -> list[dict[str, Any]]:
    return [
        {
            "name": t.name,
            "category": t.category,
            "description": t.description,
            "risk_level": t.risk_level,
            "side_effect_class": t.side_effect_class,
            "parameters": t.parameters,
        }
        for t in SHARED_TOOLS.values()
    ]
