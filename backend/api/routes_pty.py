"""Authenticated interactive PTY WebSocket terminal (`/ws/v1/terminal`).

Uses Python stdlib `pty` (zero extra deps), strictly workspace-jailed, scrubs secrets,
and checks WorkspaceMember authorization + PolicyEngine execution_mode before spawning.
"""

from __future__ import annotations

import asyncio
import contextlib
import errno
import fcntl
import os
import pty
import signal
import struct
import termios

import jwt
from fastapi import APIRouter, Query, WebSocket, WebSocketDisconnect
from sqlalchemy import select

from backend.models import RevokedToken, Workspace, WorkspaceMember
from backend.security.auth import decode_access_token
from backend.terminal.engine import resolve_workspace_cwd

router = APIRouter(tags=["terminal-pty"])

_SCRUB_PREFIXES = (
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


def _set_winsize(fd: int, rows: int, cols: int) -> None:
    rows = max(5, min(rows, 200))
    cols = max(20, min(cols, 400))
    winsize = struct.pack("HHHH", rows, cols, 0, 0)
    fcntl.ioctl(fd, termios.TIOCSWINSZ, winsize)


@router.websocket("/ws/v1/terminal")
async def websocket_terminal_pty(
    websocket: WebSocket,
    workspace_id: str = Query(...),
    token: str = Query(...),
) -> None:
    settings = websocket.app.state.settings
    db_manager = websocket.app.state.db_manager
    terminal_engine = websocket.app.state.terminal_engine

    try:
        payload = decode_access_token(token, settings)
        user_id = str(payload.get("sub", ""))
        jti = str(payload.get("jti", ""))
        if not user_id or not jti:
            await websocket.close(code=4401)
            return
    except jwt.PyJWTError:
        await websocket.close(code=4401)
        return

    async with db_manager.sessionmaker() as db:
        rev = await db.execute(select(RevokedToken.jti).where(RevokedToken.jti == jti))
        if rev.scalar_one_or_none() is not None:
            await websocket.close(code=4401)
            return
        res = await db.execute(
            select(Workspace, WorkspaceMember.role)
            .join(WorkspaceMember, WorkspaceMember.workspace_id == Workspace.id)
            .where(Workspace.id == workspace_id, WorkspaceMember.user_id == user_id)
        )
        row = res.first()
        if row is None:
            await websocket.close(code=4403)
            return
        ws_obj: Workspace = row[0]
        if ws_obj.execution_mode == "read_only":
            await websocket.close(code=4403)
            return

    cwd = resolve_workspace_cwd(terminal_engine.workspace_root, workspace_id)
    await websocket.accept()

    master_fd, slave_fd = pty.openpty()
    _set_winsize(master_fd, 28, 100)

    child_env = {k: v for k, v in os.environ.items() if not k.startswith(_SCRUB_PREFIXES)}
    child_env["TERM"] = "xterm-256color"

    shell = "/bin/bash" if os.path.exists("/bin/bash") else "/bin/sh"
    pid = os.fork()
    if pid == 0:
        try:
            os.setsid()
            fcntl.ioctl(slave_fd, termios.TIOCSCTTY, 0)
            os.dup2(slave_fd, 0)
            os.dup2(slave_fd, 1)
            os.dup2(slave_fd, 2)
            os.close(master_fd)
            os.close(slave_fd)
            os.chdir(str(cwd))
            os.execve(shell, [shell, "-i"], child_env)
        except Exception:
            os._exit(1)

    os.close(slave_fd)
    flags = fcntl.fcntl(master_fd, fcntl.F_GETFL)
    fcntl.fcntl(master_fd, fcntl.F_SETFL, flags | os.O_NONBLOCK)

    loop = asyncio.get_running_loop()
    done = asyncio.Event()

    def _on_pty_readable() -> None:
        try:
            data = os.read(master_fd, 4096)
            if not data:
                done.set()
                return
            asyncio.create_task(
                websocket.send_json(
                    {"type": "output", "data": data.decode("utf-8", errors="replace")}
                )
            )
        except OSError as exc:
            if exc.errno not in (errno.EAGAIN, errno.EWOULDBLOCK):
                done.set()

    loop.add_reader(master_fd, _on_pty_readable)
    await websocket.send_json({"type": "ready", "cwd": str(cwd)})

    async def _ws_reader() -> None:
        try:
            while not done.is_set():
                msg = await websocket.receive_json()
                mtype = msg.get("type")
                if mtype == "input":
                    raw = str(msg.get("data", ""))
                    os.write(master_fd, raw.encode("utf-8"))
                elif mtype == "resize":
                    _set_winsize(master_fd, int(msg.get("rows", 28)), int(msg.get("cols", 100)))
                elif mtype == "signal" and msg.get("name") == "SIGINT":
                    with contextlib.suppress(ProcessLookupError):
                        os.killpg(os.getpgid(pid), signal.SIGINT)
                elif mtype == "close":
                    done.set()
                    break
        except (WebSocketDisconnect, Exception):
            done.set()

    reader_task = asyncio.create_task(_ws_reader())
    await done.wait()
    reader_task.cancel()
    with contextlib.suppress(Exception):
        loop.remove_reader(master_fd)
    with contextlib.suppress(OSError):
        os.close(master_fd)
    with contextlib.suppress(ProcessLookupError):
        os.killpg(os.getpgid(pid), signal.SIGTERM)
    with contextlib.suppress(ChildProcessError):
        os.waitpid(pid, os.WNOHANG)
    with contextlib.suppress(Exception):
        await websocket.close()
