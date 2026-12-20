"""Authenticated WebSocket `/ws/v1/events` with replay from `last_event_seq`."""

from __future__ import annotations

import asyncio

import jwt
from fastapi import APIRouter, Query, WebSocket, WebSocketDisconnect
from sqlalchemy import select

from backend.models import RevokedToken, WorkspaceMember
from backend.security.auth import decode_access_token

router = APIRouter(tags=["realtime"])


@router.websocket("/ws/v1/events")
async def websocket_events(
    websocket: WebSocket,
    workspace_id: str = Query(...),
    token: str = Query(...),
    last_event_seq: int = Query(default=0, ge=0),
) -> None:
    settings = websocket.app.state.settings
    db_manager = websocket.app.state.db_manager
    event_bus = websocket.app.state.event_bus

    # Authenticate & verify workspace membership before accepting stream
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
        revoked = await db.execute(select(RevokedToken.jti).where(RevokedToken.jti == jti))
        if revoked.scalar_one_or_none() is not None:
            await websocket.close(code=4401)
            return
        member = await db.execute(
            select(WorkspaceMember.role).where(
                WorkspaceMember.workspace_id == workspace_id,
                WorkspaceMember.user_id == user_id,
            )
        )
        if member.scalar_one_or_none() is None:
            await websocket.close(code=4403)
            return

    await websocket.accept()
    queue = event_bus.subscribe(workspace_id)
    try:
        if last_event_seq >= 0:
            async with db_manager.sessionmaker() as db:
                missed = await event_bus.replay_since(
                    db, workspace_id=workspace_id, last_event_seq=last_event_seq
                )
            for ev in missed:
                await websocket.send_json(ev)

        while True:
            try:
                ev = await asyncio.wait_for(queue.get(), timeout=25.0)
                await websocket.send_json(ev)
            except TimeoutError:
                await websocket.send_json({"event_type": "ping"})
    except WebSocketDisconnect:
        pass
    finally:
        event_bus.unsubscribe(workspace_id, queue)
