"""Persistent task state machine, checkpointing, cancellation, and restart recovery."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.core.events import EventBus
from backend.core.intelligence.classifier import ClassificationResult
from backend.models import Task, TaskStep

ALLOWED_TRANSITIONS: dict[str, set[str]] = {
    "PENDING": {"PLANNING", "PLANNED", "RUNNING", "CANCELLED"},
    "PLANNING": {"PLANNED", "FAILED", "CANCELLED"},
    "PLANNED": {"RUNNING", "WAITING_APPROVAL", "CANCELLED"},
    "RUNNING": {
        "WAITING_APPROVAL",
        "RETRYING",
        "VERIFYING",
        "COMPLETED",
        "PARTIAL",
        "FAILED",
        "CANCELLED",
        "INTERRUPTED",
    },
    "WAITING_APPROVAL": {"RUNNING", "CANCELLED", "FAILED", "INTERRUPTED"},
    "RETRYING": {"RUNNING", "FAILED", "CANCELLED", "INTERRUPTED"},
    "VERIFYING": {"COMPLETED", "PARTIAL", "FAILED", "CANCELLED", "INTERRUPTED"},
    "INTERRUPTED": {"RESUMING", "FAILED", "CANCELLED"},
    "RESUMING": {"RUNNING", "FAILED", "CANCELLED"},
    "COMPLETED": set(),
    "PARTIAL": set(),
    "FAILED": {"RESUMING"},
    "CANCELLED": set(),
}


class CancellationRegistry:
    """In-process cancellation signals keyed by task_id."""

    def __init__(self) -> None:
        self._events: dict[str, asyncio.Event] = {}

    def register(self, task_id: str) -> asyncio.Event:
        ev = self._events.get(task_id)
        if ev is None:
            ev = asyncio.Event()
            self._events[task_id] = ev
        return ev

    def cancel(self, task_id: str) -> None:
        ev = self._events.setdefault(task_id, asyncio.Event())
        ev.set()

    def is_cancelled(self, task_id: str) -> bool:
        ev = self._events.get(task_id)
        return ev.is_set() if ev is not None else False

    def clear(self, task_id: str) -> None:
        self._events.pop(task_id, None)


class TaskManager:
    """Manages persisted tasks, transitions, checkpoints, and crash recovery."""

    def __init__(self, event_bus: EventBus) -> None:
        self.event_bus = event_bus
        self.cancellations = CancellationRegistry()

    async def create_task_from_classification(
        self,
        db: AsyncSession,
        *,
        workspace_id: str,
        user_id: str | None,
        objective: str,
        classification: ClassificationResult,
        conversation_id: str | None = None,
        routing_mode: str = "auto",
        execution_mode: str = "approval_required",
        title: str | None = None,
        idempotency_key: str | None = None,
    ) -> Task:
        if idempotency_key:
            existing = await db.execute(
                select(Task).where(
                    Task.workspace_id == workspace_id,
                    Task.idempotency_key == idempotency_key,
                )
            )
            found = existing.scalar_one_or_none()
            if found is not None:
                return found

        task_title = (title or objective[:80]).strip()
        task = Task(
            workspace_id=workspace_id,
            conversation_id=conversation_id,
            created_by=user_id,
            title=task_title,
            objective=objective,
            task_class=classification.task_class,
            state="PLANNED",
            routing_mode=routing_mode,
            execution_mode=execution_mode,
            idempotency_key=idempotency_key,
            plan_json={
                "complexity": classification.complexity,
                "reason": classification.reason,
                "needs_tools": classification.needs_tools,
                "requires_coding": classification.requires_coding,
                "requires_reasoning": classification.requires_reasoning,
                "requires_vision": classification.requires_vision,
                "requires_research": classification.requires_research,
                "estimated_min_context": classification.estimated_min_context,
            },
        )
        db.add(task)
        await db.flush()

        for s in classification.plan:
            db.add(
                TaskStep(
                    task_id=task.id,
                    workspace_id=workspace_id,
                    step_order=s.step_order,
                    agent_role=s.agent_role,
                    title=s.title,
                    state="PENDING",
                    side_effect_class=s.side_effect_class,
                    depends_on_json=list(s.depends_on),
                )
            )
        await db.flush()
        await self.event_bus.publish(
            db,
            workspace_id=workspace_id,
            task_id=task.id,
            event_type="task.created",
            payload={
                "task_id": task.id,
                "title": task.title,
                "task_class": task.task_class,
                "state": task.state,
                "step_count": len(classification.plan),
            },
        )
        return task

    async def transition(
        self,
        db: AsyncSession,
        task: Task,
        new_state: str,
        *,
        error: dict[str, Any] | None = None,
        result: dict[str, Any] | None = None,
    ) -> Task:
        allowed = ALLOWED_TRANSITIONS.get(task.state, set())
        if new_state not in allowed and new_state != task.state:
            raise ValueError(f"Illegal task state transition: {task.state} -> {new_state}")
        prev = task.state
        task.state = new_state
        task.updated_at = datetime.now(UTC)
        if error is not None:
            task.error_json = error
        if result is not None:
            task.result_json = result
        await db.flush()
        await self.event_bus.publish(
            db,
            workspace_id=task.workspace_id,
            task_id=task.id,
            event_type="task.state_changed",
            payload={"from": prev, "to": new_state, "error": error},
        )
        return task

    async def checkpoint_step(
        self,
        db: AsyncSession,
        step: TaskStep,
        *,
        state: str,
        output_snapshot: dict[str, Any] | None = None,
        error_json: dict[str, Any] | None = None,
    ) -> TaskStep:
        now = datetime.now(UTC)
        step.state = state
        step.checkpoint_seq += 1
        if state == "RUNNING":
            step.attempt += 1
            if step.started_at is None:
                step.started_at = now
        if state in {"COMPLETED", "FAILED", "CANCELLED", "SKIPPED"}:
            step.completed_at = now
        if output_snapshot is not None:
            step.output_snapshot = output_snapshot
        if error_json is not None:
            step.error_json = error_json
        await db.flush()

        ev_type = (
            "step.started"
            if state == "RUNNING"
            else ("step.completed" if state == "COMPLETED" else "step.failed")
        )
        await self.event_bus.publish(
            db,
            workspace_id=step.workspace_id,
            task_id=step.task_id,
            event_type=ev_type,
            payload={
                "step_id": step.id,
                "step_order": step.step_order,
                "agent_role": step.agent_role,
                "title": step.title,
                "state": step.state,
                "checkpoint_seq": step.checkpoint_seq,
            },
        )
        return step

    async def recover_interrupted_on_startup(self, db: AsyncSession) -> list[str]:
        """Mark tasks left active before a restart as INTERRUPTED (safe recovery)."""
        active_states = ("RUNNING", "VERIFYING", "RETRYING")
        res = await db.execute(select(Task).where(Task.state.in_(active_states)))
        recovered: list[str] = []
        for task in res.scalars().all():
            await self.transition(
                db,
                task,
                "INTERRUPTED",
                error={
                    "code": "PROCESS_RESTARTED",
                    "message": (
                        "Task was active during restart; inspect side effects before resuming."
                    ),
                },
            )
            recovered.append(task.id)
        return recovered
