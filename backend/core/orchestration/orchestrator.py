"""Sequential and parallel DAG orchestrator with failure isolation and handoffs."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from backend.agents.registry import AGENT_DEFINITIONS
from backend.core.events import EventBus
from backend.core.task_manager.state_machine import TaskManager
from backend.models import Task, TaskStep

StepExecutor = Callable[[Task, TaskStep, dict[int, dict[str, Any]]], Awaitable[dict[str, Any]]]


class Orchestrator:
    """Executes persisted task step DAGs with bounded concurrency and failure isolation."""

    def __init__(
        self,
        *,
        task_manager: TaskManager,
        event_bus: EventBus,
        max_concurrency: int = 2,
    ) -> None:
        self.task_manager = task_manager
        self.event_bus = event_bus
        self.max_concurrency = max(1, max_concurrency)

    async def execute_task_dag(
        self,
        db: AsyncSession,
        task_id: str,
        executor: StepExecutor,
    ) -> Task:
        res = await db.execute(
            select(Task).options(selectinload(Task.steps)).where(Task.id == task_id)
        )
        task = res.scalar_one()
        if task.state in {"COMPLETED", "CANCELLED"}:
            return task

        self.task_manager.cancellations.register(task.id)
        if task.state != "RUNNING":
            await self.task_manager.transition(db, task, "RUNNING")
            await db.commit()

        steps_by_order: dict[int, TaskStep] = {s.step_order: s for s in task.steps}
        outputs: dict[int, dict[str, Any]] = {
            s.step_order: s.output_snapshot
            for s in task.steps
            if s.state == "COMPLETED" and s.output_snapshot is not None
        }
        completed: set[int] = {s.step_order for s in task.steps if s.state == "COMPLETED"}
        failed: set[int] = set()
        skipped: set[int] = set()

        sem = asyncio.Semaphore(self.max_concurrency)

        while True:
            if self.task_manager.cancellations.is_cancelled(task.id):
                await self.task_manager.transition(db, task, "CANCELLED")
                await db.commit()
                self.task_manager.cancellations.clear(task.id)
                return task

            pending = [
                s
                for s in steps_by_order.values()
                if s.step_order not in completed
                and s.step_order not in failed
                and s.step_order not in skipped
            ]
            if not pending:
                break

            # Isolate failures: skip steps whose upstream dependency failed/skipped
            newly_skipped = False
            for s in list(pending):
                deps = list(s.depends_on_json or [])
                if any(d in failed or d in skipped for d in deps):
                    await self.task_manager.checkpoint_step(
                        db,
                        s,
                        state="SKIPPED",
                        error_json={
                            "code": "DEPENDENCY_FAILED",
                            "message": "Skipped because an upstream dependency did not succeed.",
                        },
                    )
                    skipped.add(s.step_order)
                    newly_skipped = True
            if newly_skipped:
                await db.commit()
                continue

            ready = [s for s in pending if all(d in completed for d in (s.depends_on_json or []))]
            if not ready:
                # Cycle or unresolved dependency safety guard
                await self.task_manager.transition(
                    db,
                    task,
                    "FAILED",
                    error={"code": "DAG_DEADLOCK", "message": "Unresolvable step dependencies."},
                )
                await db.commit()
                return task

            # Checkpoint wave as RUNNING sequentially on session, then execute concurrently
            for s in ready:
                await self.task_manager.checkpoint_step(db, s, state="RUNNING")
                agent_def = AGENT_DEFINITIONS.get(s.agent_role)
                await self.event_bus.publish(
                    db,
                    workspace_id=task.workspace_id,
                    task_id=task.id,
                    event_type="agent.status",
                    payload={
                        "agent_role": s.agent_role,
                        "display_name": agent_def.display_name if agent_def else s.agent_role,
                        "step_order": s.step_order,
                        "status": "running",
                    },
                )
            await db.commit()

            async def _run_one(
                step: TaskStep,
            ) -> tuple[TaskStep, dict[str, Any] | None, str | None]:
                async with sem:
                    try:
                        # Pass read-only snapshot of upstream outputs for structured handoff
                        dep_outputs = {
                            d: outputs[d] for d in (step.depends_on_json or []) if d in outputs
                        }
                        out = await executor(task, step, dep_outputs)
                        return step, out, None
                    except Exception as exc:
                        return step, None, str(exc)

            wave_results = await asyncio.gather(*(_run_one(s) for s in ready))

            for step, out, err in wave_results:
                if err is not None:
                    failed.add(step.step_order)
                    await self.task_manager.checkpoint_step(
                        db,
                        step,
                        state="FAILED",
                        error_json={"code": "STEP_ERROR", "message": err[:400]},
                    )
                else:
                    completed.add(step.step_order)
                    outputs[step.step_order] = out or {}
                    await self.task_manager.checkpoint_step(
                        db, step, state="COMPLETED", output_snapshot=out or {}
                    )
            await db.commit()

        final_state = "COMPLETED" if not failed else ("PARTIAL" if completed else "FAILED")
        await self.task_manager.transition(
            db,
            task,
            final_state,
            result={
                "completed_steps": sorted(completed),
                "failed_steps": sorted(failed),
                "skipped_steps": sorted(skipped),
                "handoffs": outputs,
            },
        )
        await db.commit()
        self.task_manager.cancellations.clear(task.id)
        return task
