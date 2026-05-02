"""
GET /stream/{task_id} — SSE stream of progress + complete events.

Drains the task's asyncio.Queue. Producer (api/runner.py) pushes
ProgressEvent objects, then a CompleteEvent, then a None sentinel.
This handler maps each typed event to a sse-starlette ServerSentEvent
with the correct `event:` name and JSON `data:` payload.
"""
from __future__ import annotations

from typing import AsyncIterator

from fastapi import APIRouter, Depends, HTTPException, status
from sse_starlette.sse import EventSourceResponse, ServerSentEvent

from api.models import CompleteEvent, ProgressEvent
from api.store import TaskState, TaskStore, get_store

router = APIRouter()


def _to_sse(event: ProgressEvent | CompleteEvent) -> ServerSentEvent:
    if isinstance(event, CompleteEvent):
        return ServerSentEvent(event="complete", data=event.model_dump_json())
    return ServerSentEvent(event="progress", data=event.model_dump_json())


async def _event_stream(state: TaskState) -> AsyncIterator[ServerSentEvent]:
    # Replay any events the producer emitted before the client connected.
    # progress_history covers the running/completed markers; if the run
    # already finished, also surface the cached CompleteEvent.
    for cached in state.progress_history:
        yield _to_sse(cached)
    if state.finished and state.final is not None:
        yield _to_sse(state.final)
        return

    while True:
        evt = await state.queue.get()
        if evt is None:
            return
        yield _to_sse(evt)


@router.get("/stream/{task_id}")
async def stream_task(
    task_id: str,
    store: TaskStore = Depends(get_store),
) -> EventSourceResponse:
    state = store.get(task_id)
    if state is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"unknown task_id: {task_id}",
        )
    return EventSourceResponse(_event_stream(state))
