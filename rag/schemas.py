"""Internal data contracts for the rag/ package.

Kept here (rather than core/schemas.py) because they describe rag-internal
plumbing: a chunk, a single retrieval hit, a bundle of hits. The cross-module
contract surfaced into agents is `core.schemas.CodeChunkContext`, which the
ContextEnricher constructs from RetrievalResult instances.
"""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

ChunkType = Literal["function", "class", "method", "module"]


class CodeChunk(BaseModel):
    """One indexable unit of source code (function / class / method / module)."""

    model_config = ConfigDict(frozen=True)

    id: str = Field(..., description="Stable id: f'{file_path}:{start_line}-{end_line}'")
    file_path: str = Field(..., description="Path relative to the indexed repo root")
    start_line: int = Field(..., ge=1)
    end_line: int = Field(..., ge=1)
    chunk_type: ChunkType
    symbol_names: list[str] = Field(
        default_factory=list,
        description="Identifiers extracted from the chunk (function/class/method names)",
    )
    content: str = Field(..., min_length=1, description="Raw source text of the chunk")


class RetrievalResult(BaseModel):
    """A single chunk returned by the Retriever, plus the fused score."""

    model_config = ConfigDict(frozen=True)

    chunk: CodeChunk
    score: float = Field(..., description="RRF score after fusing BM25 + dense ranks")


class RetrievalContext(BaseModel):
    """Bundle of hits returned for one ContextEnricher query."""

    model_config = ConfigDict(frozen=True)

    query: str
    results: list[RetrievalResult] = Field(default_factory=list)
