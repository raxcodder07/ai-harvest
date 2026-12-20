"""Persistent real-time event bus with per-workspace fan-out and replay support."""

from __future__ import annotations

import asyncio
from collections import defaultdict
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.models import RealtimeEvent
from backend.monitoring.logging import redact_data


class EventBus:
    """In-process pub/sub backed by `realtime_events` table for WebSocket replay."""

    def __init__(self) -> None:
        self._subscribers: dict[str, set[asyncio.Queue[dict[str, Any]]]] = defaultdict(set)

    def subscribe(self, workspace_id: str) -> asyncio.Queue[dict[str, Any]]:
        queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=256)
        self._subscribers[workspace_id].add(queue)
        return queue

    def unsubscribe(self, workspace_id: str, queue: asyncio.Queue[dict[str, Any]]) -> None:
        subs = self._subscribers.get(workspace_id)
        if subs is not None:
            subs.discard(queue)
            if not subs:
                self._subscribers.pop(workspace_id, None)

    async def publish(
        self,
        db: AsyncSession,
        *,
        workspace_id: str,
        event_type: str,
        payload: dict[str, Any],
        task_id: str | None = None,
    ) -> dict[str, Any]:
        """Persist event row (redacted) and push to live subscribers."""
        clean_payload = redact_data(payload)
        row = RealtimeEvent(
            workspace_id=workspace_id,
            task_id=task_id,
            event_type=event_type,
            payload_json=clean_payload,
            created_at=datetime.now(UTC),
        )
        db.add(row)
        await db.flush()
        envelope = {
            "seq": row.seq,
            "event_id": row.event_id,
            "event_type": row.event_type,
            "workspace_id": row.workspace_id,
            "task_id": row.task_id,
            "timestamp": row.created_at.isoformat(),
            "data": clean_payload,
        }
        for queue in list(self._subscribers.get(workspace_id, ())):
            try:
                queue.put_nowait(envelope)
            except asyncio.QueueFull:
                # Drop oldest frame so slow UI cannot stall task execution
                try:
                    queue.get_nowait()
                    queue.put_nowait(envelope)
                except asyncio.QueueEmpty:
                    pass
        return envelope

    async def replay_since(
        self,
        db: AsyncSession,
        *,
        workspace_id: str,
        last_event_seq: int,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        """Replay persisted events after `last_event_seq` for reliable WS reconnects."""
        safe_limit = max(1, min(limit, 500))
        res = await db.execute(
            select(RealtimeEvent)
            .where(
                RealtimeEvent.workspace_id == workspace_id,
                RealtimeEvent.seq > last_event_seq,
            )
            .order_by(RealtimeEvent.seq.asc())
            .limit(safe_limit)
        )
        return [
            {
                "seq": row.seq,
                "event_id": row.event_id,
                "event_type": row.event_type,
                "workspace_id": row.workspace_id,
                "task_id": row.task_id,
                "timestamp": row.created_at.isoformat(),
                "data": row.payload_json,
            }
            for row in res.scalars().all()
        ]
