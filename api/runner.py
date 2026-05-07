"""
Background driver that runs the ParallelOrchestrator for an HTTP task
and pushes SSE events into the task's queue.

Per CLAUDE.md the API layer must not contain business logic — this
module only adapts orchestrator outputs into wire events. Aggregation
and report rendering are delegated to the existing core modules.

v0.4: when ``context`` is supplied the orchestrator enriches every
agent's prompt with retrieved chunks + commit_message; when None the
behaviour is byte-for-byte identical to v0.2.
"""
from __future__ import annotations

import asyncio
import logging
from typing import Optional

from api.models import CompleteEvent, ProgressEvent
from api.store import TaskState
from core.agents.aggregator import aggregate
from core.agents.base_agent import BaseAgent
from core.orchestrator.parallel import ParallelOrchestrator
from core.reporter.markdown_builder import build_markdown_report
from core.schemas import CodeChange, ReviewContext, ReviewResult

logger = logging.getLogger(__name__)


def _running_event(agent_name: str) -> ProgressEvent:
    return ProgressEvent(agent_name=agent_name, status="running")


def _completed_event(result: ReviewResult) -> ProgressEvent:
    return ProgressEvent(
        agent_name=result.agent_name,
        status="completed",
        issues_count=len(result.issues),
        duration_ms=result.duration_ms,
    )


def _failed_event(agent_name: str, exc: BaseException) -> ProgressEvent:
    return ProgressEvent(
        agent_name=agent_name,
        status="failed",
        error=f"{type(exc).__name__}: {exc}",
    )


async def run_review(
    state: TaskState,
    agents: list[BaseAgent],
    changes: list[CodeChange],
    max_concurrency: Optional[int] = None,
    context: Optional[ReviewContext] = None,
) -> None:
    """Drive a single review task to completion and emit SSE events.

    Always pushes a final ``None`` sentinel to unblock the SSE consumer.
    Never raises — orchestrator failures are surfaced via events.
    """
    queue = state.queue

    # Emit initial "running" markers so the frontend can light up cards
    # before any agent finishes. Order matches the configured agent list.
    for agent in agents:
        evt = _running_event(agent.name)
        state.progress_history.append(evt)
        await queue.put(evt)

    async def _on_progress(agent_name: str, outcome: object) -> None:
        if isinstance(outcome, BaseException):
            evt = _failed_event(agent_name, outcome)
        else:
            assert isinstance(outcome, ReviewResult)
            evt = _completed_event(outcome)
        state.progress_history.append(evt)
        await queue.put(evt)

    orch = ParallelOrchestrator(
        agents=agents,
        progress_callback=_on_progress,
        max_concurrency=max_concurrency,
    )

    try:
        results = await orch.run(changes, context=context)
    except Exception as exc:
        logger.exception("orchestrator crashed for task %s", state.task_id)
        complete = CompleteEvent(
            issues=[],
            full_report=f"Review failed: {type(exc).__name__}: {exc}",
            failed_agents=[a.name for a in agents],
        )
    else:
        successes: list[ReviewResult] = [
            r for r in results if isinstance(r, ReviewResult)
        ]
        failed = [
            agents[i].name
            for i, r in enumerate(results)
            if isinstance(r, BaseException)
        ]
        merged = aggregate(results)
        report_md = build_markdown_report(successes)
        complete = CompleteEvent(
            issues=merged,
            full_report=report_md,
            failed_agents=failed,
        )

    state.final = complete
    state.finished = True
    await queue.put(complete)
    # Sentinel — signals the SSE handler that the producer is done.
    await queue.put(None)


def schedule_review(
    state: TaskState,
    agents: list[BaseAgent],
    changes: list[CodeChange],
    max_concurrency: Optional[int] = None,
    context: Optional[ReviewContext] = None,
) -> "asyncio.Task[None]":
    """Schedule run_review on the running event loop and return the task.

    Caller should hold a reference to keep the task from being GC'd; we
    attach a done-callback that simply logs unexpected exceptions.
    """
    task = asyncio.create_task(
        run_review(state, agents, changes, max_concurrency, context)
    )

    def _log_done(t: "asyncio.Task[None]") -> None:
        if t.cancelled():
            logger.info("review task %s cancelled", state.task_id)
            return
        exc = t.exception()
        if exc is not None:
            logger.exception(
                "review task %s ended with unhandled exception",
                state.task_id,
                exc_info=exc,
            )

    task.add_done_callback(_log_done)
    return task
