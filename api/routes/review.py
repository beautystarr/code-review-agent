"""
POST /review — schedule a review task and return its id.

Per CLAUDE.md: "POST /review 立即返回 task_id, 不阻塞". The orchestrator
runs as an asyncio background task; SSE clients consume progress via
GET /stream/{task_id}.

v0.4 additions:
- ``commit_message`` is forwarded to every Agent via ReviewContext.
- ``use_rag=True`` + ``repo_index_id`` build a ContextEnricher backed by
  the Milvus collection produced by POST /index. RAG failures are
  silent: an enrichment exception falls back to v0.2 behaviour.
"""
from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, HTTPException, status

from api.agents_factory import AgentFactory, get_agent_factory
from api.models import ReviewRequest, ReviewResponse
from api.runner import schedule_review
from api.store import TaskStore, get_store
from core.context.enricher import ContextEnricher
from core.parser.diff_parser import parse_diff_text
from core.parser.github_parser import GitHubParserError, fetch_pr_diff
from core.schemas import ReviewContext

logger = logging.getLogger(__name__)
router = APIRouter()


async def _build_context(
    payload: ReviewRequest, changes
) -> tuple[ReviewContext | None, bool]:
    """Return (context, rag_active).

    - When ``use_rag`` is False, returns (commit-only context or None, False)
      so the orchestrator behaves like v0.2.
    - When ``use_rag`` is True, attempts retrieval; on failure logs a
      warning and falls back to a commit-only context (still rag_active=False
      so the client can tell the difference).
    """
    if not payload.use_rag:
        if payload.commit_message:
            return (
                ReviewContext(
                    changes=list(changes),
                    retrieved_chunks=[],
                    commit_message=payload.commit_message,
                ),
                False,
            )
        return (None, False)

    # Lazy import — only pay the pymilvus / httpx cost when RAG is on.
    from rag.retriever import Retriever

    assert payload.repo_index_id is not None  # validated on the model

    retriever = Retriever(collection_name=payload.repo_index_id)
    try:
        enricher = ContextEnricher(retriever=retriever)
        context = await enricher.enrich(
            changes, commit_message=payload.commit_message
        )
    except Exception as exc:
        logger.warning(
            "RAG enrichment failed (%s); falling back to commit-only context",
            exc,
        )
        await retriever.aclose()
        return (
            ReviewContext(
                changes=list(changes),
                retrieved_chunks=[],
                commit_message=payload.commit_message,
            ),
            False,
        )
    finally:
        # The Retriever owns one client; close it now since the orchestrator
        # already has the resolved chunks. ContextEnricher does not retain it.
        await retriever.aclose()

    return (context, len(context.retrieved_chunks) > 0)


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

    context, rag_active = await _build_context(payload, changes)

    state = store.create()
    schedule_review(state, agents, changes, context=context)
    logger.info(
        "scheduled review task %s with %d agent(s) over %d change(s) "
        "(use_rag=%s, rag_active=%s)",
        state.task_id,
        len(agents),
        len(changes),
        payload.use_rag,
        rag_active,
    )
    return ReviewResponse(task_id=state.task_id, rag_active=rag_active)
