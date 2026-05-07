"""Hybrid retriever for the RAG pipeline.

Performs:
1. Dense ANN search over the ``dense_vector`` field (cosine).
2. BM25 search over the ``content`` field (sparse, computed by Milvus
   from the BM25 Function declared at index time).
3. Fuses the two ranked lists with RRF (Reciprocal Rank Fusion).

Failure mode (per CLAUDE.md):
    禁止 RAG 检索失败时阻塞主流程（必须有降级路径）
The Retriever therefore catches every internal exception and returns an
empty :class:`RetrievalContext`. The ContextEnricher is the layer that
escalates this to “skip RAG, run unaugmented review”.
"""
from __future__ import annotations

import logging
import os
from typing import Optional

from pymilvus import AnnSearchRequest, MilvusClient, RRFRanker

from rag.embedder import Embedder
from rag.schemas import CodeChunk, RetrievalContext, RetrievalResult

logger = logging.getLogger(__name__)


def _default_milvus_uri() -> str:
    return os.getenv("milvus_host", "./milvus/milvus_love.db").strip()


_OUTPUT_FIELDS = (
    "id",
    "file_path",
    "start_line",
    "end_line",
    "chunk_type",
    "symbol_names",
    "content",
)


class Retriever:
    """Hybrid retriever — owns its Milvus client + embedder.

    Cheap to construct; expensive resources are created lazily so the
    main API process can hold a singleton without paying the cost when
    ``use_rag`` is False.
    """

    def __init__(
        self,
        collection_name: str,
        *,
        milvus_uri: Optional[str] = None,
        embedder: Optional[Embedder] = None,
        client: Optional[MilvusClient] = None,
    ) -> None:
        self._collection_name = collection_name
        self._milvus_uri = milvus_uri or _default_milvus_uri()
        self._client = client
        self._embedder = embedder
        self._owns_client = client is None
        self._owns_embedder = embedder is None

    def _get_client(self) -> MilvusClient:
        if self._client is None:
            self._client = MilvusClient(uri=self._milvus_uri)
        return self._client

    def _get_embedder(self) -> Embedder:
        if self._embedder is None:
            self._embedder = Embedder()
        return self._embedder

    async def aclose(self) -> None:
        if self._owns_embedder and self._embedder is not None:
            await self._embedder.aclose()
        if self._owns_client and self._client is not None:
            self._client.close()

    async def search(
        self,
        query: str,
        top_k: int = 5,
        rrf_k: int = 60,
    ) -> RetrievalContext:
        """Run hybrid search; never raises.

        ``query`` is used as both the BM25 text and the dense input.
        Returns an empty context on any failure — callers must check
        ``len(result.results)`` rather than relying on exceptions.
        """
        if not query.strip():
            return RetrievalContext(query=query, results=[])

        try:
            client = self._get_client()
            if not client.has_collection(self._collection_name):
                logger.warning(
                    "retriever: collection %s does not exist; returning empty context",
                    self._collection_name,
                )
                return RetrievalContext(query=query, results=[])

            client.load_collection(self._collection_name)

            embedder = self._get_embedder()
            dense_vec = (await embedder.embed([query]))[0]

            dense_req = AnnSearchRequest(
                data=[dense_vec],
                anns_field="dense_vector",
                param={"metric_type": "COSINE"},
                limit=top_k * 2,
            )
            sparse_req = AnnSearchRequest(
                data=[query],
                anns_field="sparse_vector",
                param={"metric_type": "BM25"},
                limit=top_k * 2,
            )

            hits_list = client.hybrid_search(
                collection_name=self._collection_name,
                reqs=[dense_req, sparse_req],
                ranker=RRFRanker(rrf_k),
                limit=top_k,
                output_fields=list(_OUTPUT_FIELDS),
            )
        except Exception as exc:
            # Soft-fail: log and degrade. Aligns with the project rule
            # that RAG must never block the main review flow.
            logger.warning("retriever: search failed (%s); degrading", exc)
            return RetrievalContext(query=query, results=[])

        if not hits_list:
            return RetrievalContext(query=query, results=[])

        results: list[RetrievalResult] = []
        for hit in hits_list[0]:
            entity = hit.get("entity", hit)
            chunk = _row_to_chunk(entity)
            if chunk is None:
                continue
            score = float(hit.get("distance", hit.get("score", 0.0)))
            results.append(RetrievalResult(chunk=chunk, score=score))

        return RetrievalContext(query=query, results=results)


def _row_to_chunk(row: dict) -> Optional[CodeChunk]:
    """Best-effort hit-row → CodeChunk. Drops malformed rows."""
    try:
        symbols_raw = row.get("symbol_names", "") or ""
        symbol_names = [s for s in symbols_raw.split(",") if s]
        return CodeChunk(
            id=row["id"],
            file_path=row["file_path"],
            start_line=int(row["start_line"]),
            end_line=int(row["end_line"]),
            chunk_type=row["chunk_type"],
            symbol_names=symbol_names,
            content=row["content"],
        )
    except (KeyError, ValueError, TypeError) as exc:
        logger.debug("retriever: dropping malformed row (%s)", exc)
        return None
