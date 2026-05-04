"""
POST /review — schedule a review task and return its id.

Per CLAUDE.md: "POST /review 立即返回 task_id, 不阻塞". The orchestrator
runs as an asyncio background task; SSE clients consume progress via
GET /stream/{task_id}.
"""
from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, HTTPException, status

from api.agents_factory import AgentFactory, get_agent_factory
from api.models import ReviewRequest, ReviewResponse
from api.runner import schedule_review
from api.store import TaskStore, get_store
from core.parser.diff_parser import parse_diff_text
from core.parser.github_parser import GitHubParserError, fetch_pr_diff

logger = logging.getLogger(__name__)
router = APIRouter()


@router.post("/review", response_model=ReviewResponse)
async def create_review(
    payload: ReviewRequest,
    store: TaskStore = Depends(get_store),
    factory: AgentFactory = Depends(get_agent_factory),
) -> ReviewResponse:
    if payload.github_pr_url is not None:
        try:
            diff_text = await fetch_pr_diff(payload.github_pr_url)
        except GitHubParserError as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"failed to fetch PR diff: {exc}",
            ) from exc
    else:
        # Mutual-exclusivity validator on ReviewRequest guarantees one of
        # the two fields is set; if we got here, diff is non-empty.
        assert payload.diff is not None
        diff_text = payload.diff

    try:
        changes = parse_diff_text(diff_text)
    except Exception as exc:
        # unidiff raises generic Exception subclasses on malformed input.
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"failed to parse diff: {exc}",
        ) from exc

    if not changes:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="diff parsed successfully but contains no reviewable changes",
        )

    try:
        agents = factory(payload.agents)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)
        ) from exc

    state = store.create()
    schedule_review(state, agents, changes)
    logger.info(
        "scheduled review task %s with %d agent(s) over %d change(s)",
        state.task_id,
        len(agents),
        len(changes),
    )
    return ReviewResponse(task_id=state.task_id)
