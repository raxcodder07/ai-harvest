"""Sandboxed Ubuntu terminal execution engine with risk classification and timeout cleanup."""

from __future__ import annotations

import asyncio
import contextlib
import os
import re
import signal
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

RiskLevel = Literal["low", "medium", "high", "critical"]

_CRITICAL_PATTERNS = [
    re.compile(r"\brm\s+(-[a-zA-Z]*r[a-zA-Z]*f|-[a-zA-Z]*f[a-zA-Z]*r)\s+(/|\~|\$HOME|\*)", re.I),
    re.compile(r"\b(sudo|su|pkexec|mkfs|fdisk|parted|dd\s+if=|shutdown|reboot|poweroff)\b", re.I),
    re.compile(r"\b(curl|wget)\b.*\|\s*(sh|bash|zsh)\b", re.I),
    re.compile(r":\(\)\s*\{\s*:\|:&\s*\};:"),
    re.compile(r"\b(DROP\s+DATABASE|DROP\s+TABLE)\b", re.I),
    re.compile(r"(\.ssh|\.gnupg|\.aws|/etc/shadow|/etc/passwd)\b", re.I),
]

_HIGH_PATTERNS = [
    re.compile(r"\b(rm\s+-r|rm\s+-f|git\s+push\s+--force|git\s+reset\s+--hard)\b", re.I),
    re.compile(
        r"\b(chmod\s+777|chown\s+|systemctl\s+|apt\s+install|apt-get\s+|pip\s+install)\b", re.I
    ),
    re.compile(r"\b(kill\s+-9|pkill|killall)\b", re.I),
    re.compile(r"\b(\.env|id_rsa)\b", re.I),
]

_MEDIUM_PATTERNS = [
    re.compile(r"\b(mkdir|touch|cp|mv|git\s+commit|git\s+checkout|npm\s+install|uv\s+add)\b", re.I),
    re.compile(r"(>>?|tee\s+)", re.I),
]


@dataclass(frozen=True)
class CommandRisk:
    level: RiskLevel
    reason: str
    side_effect_class: str


@dataclass(frozen=True)
class CommandResult:
    command: str
    cwd: str
    stdout: str
    stderr: str
    exit_code: int
    duration_ms: int
    timed_out: bool


def classify_command_risk(command: str) -> CommandRisk:
    """Classify shell command risk statically before policy check."""
    for pat in _CRITICAL_PATTERNS:
        if pat.search(command):
            return CommandRisk(
                "critical", f"Matched critical pattern: {pat.pattern}", "destructive"
            )
    for pat in _HIGH_PATTERNS:
        if pat.search(command):
            return CommandRisk(
                "high", f"Matched high-risk pattern: {pat.pattern}", "non_idempotent"
            )
    for pat in _MEDIUM_PATTERNS:
        if pat.search(command):
            return CommandRisk(
                "medium", "Command modifies workspace files or state", "non_idempotent"
            )
    return CommandRisk("low", "Read-only / low-risk inspection command", "read_only")


def resolve_workspace_cwd(workspace_root: Path, workspace_id: str, subdir: str = "") -> Path:
    """Resolve and strictly confine cwd inside the workspace sandbox directory."""
    ws_dir = (workspace_root / workspace_id).resolve()
    ws_dir.mkdir(parents=True, exist_ok=True)
    target = (ws_dir / subdir).resolve() if subdir else ws_dir
    if target != ws_dir and ws_dir not in target.parents:
        raise ValueError("Requested directory escapes workspace isolation boundary.")
    target.mkdir(parents=True, exist_ok=True)
    return target


class TerminalEngine:
    """Executes workspace-scoped commands and tracks managed background processes."""

    def __init__(self, workspace_root: str) -> None:
        self.workspace_root = Path(workspace_root).resolve()
        self.workspace_root.mkdir(parents=True, exist_ok=True)
        self._bg_processes: dict[int, tuple[str, str, asyncio.subprocess.Process]] = {}

    async def execute(
        self,
        *,
        workspace_id: str,
        command: str,
        subdir: str = "",
        timeout_s: int = 60,
        max_output_bytes: int = 65536,
    ) -> CommandResult:
        cwd = resolve_workspace_cwd(self.workspace_root, workspace_id, subdir)
        safe_timeout = max(1, min(timeout_s, 600))
        start = time.monotonic()
        timed_out = False

        # Scrub sensitive API key env vars and ensure user-local bins are on PATH
        child_env = {
            k: v
            for k, v in os.environ.items()
            if not k.startswith(
                (
                    "AI_HARVEST_MASTER_KEY",
                    "AI_HARVEST_JWT_SECRET",
                    "OPENAI_API_KEY",
                    "GEMINI_API_KEY",
                    "ANTHROPIC_API_KEY",
                    "DEEPSEEK_API_KEY",
                    "MISTRAL_API_KEY",
                    "NVIDIA_API_KEY",
                    "CUSTOM_MODEL_API_KEY",
                )
            )
        }
        home = Path.home()
        extra_paths = [
            str(home / ".local" / "bin"),
            str(home / ".bun" / "bin"),
            "/snap/bin",
            "/usr/local/bin",
            "/usr/bin",
            "/bin",
        ]
        nvm_dir = home / ".nvm" / "versions" / "node"
        if nvm_dir.exists():
            node_bins = sorted(nvm_dir.glob("*/bin"), reverse=True)
            if node_bins:
                extra_paths.insert(1, str(node_bins[0]))
        cur_parts = [p for p in child_env.get("PATH", "").split(os.pathsep) if p]
        child_env["PATH"] = os.pathsep.join(dict.fromkeys([*extra_paths, *cur_parts]))

        proc = await asyncio.create_subprocess_shell(
            command,
            cwd=str(cwd),
            env=child_env,
            stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            start_new_session=True,
        )
        try:
            stdout_b, stderr_b = await asyncio.wait_for(proc.communicate(), timeout=safe_timeout)
            exit_code = int(proc.returncode or 0)
        except TimeoutError:
            timed_out = True
            exit_code = -9
            try:
                os.killpg(os.getpgid(proc.pid), signal.SIGTERM)
                await asyncio.sleep(0.3)
                os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
            except ProcessLookupError:
                pass
            stdout_b, stderr_b = await proc.communicate()

        duration_ms = int((time.monotonic() - start) * 1000)
        return CommandResult(
            command=command,
            cwd=str(cwd),
            stdout=stdout_b[:max_output_bytes].decode("utf-8", errors="replace"),
            stderr=stderr_b[:max_output_bytes].decode("utf-8", errors="replace"),
            exit_code=exit_code,
            duration_ms=duration_ms,
            timed_out=timed_out,
        )

    def list_processes(self, workspace_id: str) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for pid, (ws_id, cmd, proc) in list(self._bg_processes.items()):
            if ws_id != workspace_id:
                continue
            running = proc.returncode is None
            out.append(
                {
                    "pid": pid,
                    "command": cmd,
                    "running": running,
                    "exit_code": proc.returncode,
                }
            )
        return out

    async def stop_process(self, workspace_id: str, pid: int) -> bool:
        entry = self._bg_processes.get(pid)
        if entry is None or entry[0] != workspace_id:
            return False
        proc = entry[2]
        if proc.returncode is None:
            with contextlib.suppress(ProcessLookupError):
                os.killpg(os.getpgid(pid), signal.SIGTERM)
        self._bg_processes.pop(pid, None)
        return True
