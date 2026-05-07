"""POST /index and GET /index/{index_id}/status (v0.4).

Lets the frontend kick off an offline build of the RAG index (powered
by ``rag.indexer.build_index``) and poll for its completion. State is
held in-memory only — the same v0.2 rule applies (process restart
clears everything).

The route layer is intentionally thin: it never touches Milvus directly,
instead delegating to ``rag.indexer``.
"""
from __future__ import annotations

import asyncio
import logging
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, HTTPException, status

from api.models import (
    CollectionInfo,
    CollectionsResponse,
    IndexJobStatus,
    IndexRequest,
    IndexResponse,
    IndexStatusResponse,
)
from rag.indexer import _index_id_for_repo, build_index

logger = logging.getLogger(__name__)
router = APIRouter()


@dataclass
class _IndexJob:
    index_id: str
    collection_name: str
    status: IndexJobStatus = "pending"
    files_scanned: int = 0
    files_chunked: int = 0
    chunks_indexed: int = 0
    error: Optional[str] = None
    task: Optional["asyncio.Task[None]"] = field(default=None, repr=False)


_JOBS: dict[str, _IndexJob] = {}


def _reset_store() -> None:
    """Test helper — wipes the in-memory job registry."""
    _JOBS.clear()


async def _run_build(job: _IndexJob, repo_path: Path) -> None:
    job.status = "running"
    try:
        stats = await build_index(
            repo_path,
            collection_name=job.collection_name,
        )
    except Exception as exc:
        logger.exception("index job %s failed", job.index_id)
        job.status = "failed"
        job.error = f"{type(exc).__name__}: {exc}"
        return

    job.files_scanned = stats.files_scanned
    job.files_chunked = stats.files_chunked
    job.chunks_indexed = stats.chunks_indexed
    job.status = "completed"


@router.post("/index", response_model=IndexResponse)
async def create_index(payload: IndexRequest) -> IndexResponse:
    repo = Path(payload.repo_path).expanduser()
    if not repo.is_dir():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"repo_path is not a directory: {repo}",
        )

    collection = payload.collection_name or _index_id_for_repo(repo)
    index_id = str(uuid.uuid4())
    job = _IndexJob(index_id=index_id, collection_name=collection)
    _JOBS[index_id] = job

    job.task = asyncio.create_task(_run_build(job, repo))

    def _log_done(t: "asyncio.Task[None]") -> None:
        if t.cancelled():
            return
        exc = t.exception()
        if exc is not None:
            logger.exception(
                "index job %s ended with unhandled exception",
                index_id,
                exc_info=exc,
            )

    job.task.add_done_callback(_log_done)
    logger.info("scheduled index job %s for %s", index_id, repo)
    return IndexResponse(
        index_id=index_id,
        collection_name=collection,
        status=job.status,
    )


@router.get("/index/collections", response_model=CollectionsResponse)
async def list_collections() -> CollectionsResponse:
    """Return every Milvus collection that currently exists in the local DB.

    Reads the Milvus Lite file directly in a thread so the event loop is
    not blocked. Returns an empty list when the DB has no collections yet.
    """
    import asyncio
    import os

    from pymilvus import MilvusClient

    db_path = os.getenv("milvus_host", "./milvus/milvus_love.db").strip()

    def _read() -> list[CollectionInfo]:
        try:
            client = MilvusClient(db_path)
            names = client.list_collections()
            result = []
            for name in sorted(names):
                try:
                    stats = client.get_collection_stats(name)
                    count = int(stats.get("row_count", 0))
                except Exception:
                    count = 0
                result.append(CollectionInfo(collection_name=name, chunk_count=count))
            client.close()
            return result
        except Exception as exc:
            logger.warning("failed to list Milvus collections: %s", exc)
            return []

    collections = await asyncio.get_event_loop().run_in_executor(None, _read)
    return CollectionsResponse(collections=collections)


@router.get("/index/{index_id}/status", response_model=IndexStatusResponse)
async def get_index_status(index_id: str) -> IndexStatusResponse:
    job = _JOBS.get(index_id)
    if job is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"unknown index_id: {index_id}",
        )
    return IndexStatusResponse(
        index_id=job.index_id,
        collection_name=job.collection_name,
        status=job.status,
        files_scanned=job.files_scanned,
        files_chunked=job.files_chunked,
        chunks_indexed=job.chunks_indexed,
        error=job.error,
    )
