"""ContextEnricher — turns CodeChange[] + commit_message into ReviewContext.

Per CLAUDE.md (v0.4 contracts):
- ContextEnricher 只负责 RAG 检索, 不修改 diff 内容, 不调用 LLM.
- 检索失败必须静默降级, 不阻塞主流程.
- `use_rag=False` 时跳过, 行为与 v0.2 完全一致.

Strategy (per CodeChange):
1. Extract symbol candidates (function / class / method names) from the
   change's content with light regex matchers — avoids dragging tree-sitter
   into the request path.
2. Hybrid-search the Retriever once per *unique* query token; merge.
3. Tag each hit with a context_type heuristic:
     - chunk file == change file → callee   (likely the function the change calls)
     - chunk symbol matches change symbol → interface (the def itself)
     - test_/.test./_test.go file paths → related_test
     - else → caller
4. Dedup by chunk id, keep the top-N by RRF score.
"""
from __future__ import annotations

import logging
import re
from typing import Iterable, Optional

from core.schemas import CodeChange, CodeChunkContext, ContextType, ReviewContext
from rag.retriever import Retriever
from rag.schemas import RetrievalResult

logger = logging.getLogger(__name__)

# Pull function/class/method names that look like definitions OR call sites.
# Deliberately permissive — false positives are cheap (extra retrieval),
# false negatives are not.
_DEF_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\bdef\s+([A-Za-z_][A-Za-z0-9_]*)"),       # python
    re.compile(r"\bclass\s+([A-Za-z_][A-Za-z0-9_]*)"),     # python / TS
    re.compile(r"\bfunction\s+([A-Za-z_][A-Za-z0-9_]*)"),  # JS / TS
    re.compile(r"\bfunc\s+(?:\([^)]*\)\s+)?([A-Za-z_][A-Za-z0-9_]*)"),  # go
    re.compile(r"\binterface\s+([A-Za-z_][A-Za-z0-9_]*)"),  # ts / go
)
_CALL_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"([A-Za-z_][A-Za-z0-9_]{2,})\s*\("),  # any IDENT(  call
)

_DEFAULT_TOP_K_PER_QUERY = 5
_DEFAULT_TOTAL_LIMIT = 5

_TEST_PATH_FRAGMENTS: tuple[str, ...] = (
    "/test/",
    "/tests/",
    "test_",
    "_test.",
    ".test.",
    ".spec.",
)


class ContextEnricher:
    """Builds ReviewContext from CodeChange[] using a Retriever.

    The Retriever is injected so tests and the API layer can swap it
    (e.g. a noop Retriever for `use_rag=False`).
    """

    def __init__(
        self,
        retriever: Optional[Retriever] = None,
        *,
        top_k_per_query: int = _DEFAULT_TOP_K_PER_QUERY,
        total_limit: int = _DEFAULT_TOTAL_LIMIT,
    ) -> None:
        self._retriever = retriever
        self._top_k_per_query = top_k_per_query
        self._total_limit = total_limit

    async def enrich(
        self,
        changes: list[CodeChange],
        commit_message: str = "",
    ) -> ReviewContext:
        """Build a ReviewContext for the given changes.

        Returns a context with empty `retrieved_chunks` when the retriever
        is None (RAG disabled) or every retrieval call failed. The caller
        is responsible for treating that case as "fall back to v0.2 flow".
        """
        if self._retriever is None or not changes:
            return ReviewContext(
                changes=list(changes),
                retrieved_chunks=[],
                commit_message=commit_message,
            )

        queries = list(_extract_queries(changes))
        if not queries:
            return ReviewContext(
                changes=list(changes),
                retrieved_chunks=[],
                commit_message=commit_message,
            )

        # Track best score per chunk id so we keep the highest-ranked
        # version when two queries hit the same chunk.
        merged: dict[str, tuple[RetrievalResult, ContextType]] = {}
        change_files = {c.file for c in changes}
        change_symbols = {sym for c in changes for sym in _symbols_in(c.content)}

        for query in queries:
            try:
                ctx = await self._retriever.search(
                    query, top_k=self._top_k_per_query
                )
            except Exception as exc:
                # Defensive — Retriever already swallows internal errors,
                # but keep this guard so a buggy injected fake cannot
                # break the main flow either.
                logger.warning("enricher: retriever raised (%s); skipping query", exc)
                continue

            for hit in ctx.results:
                ctype = _classify(hit, change_files, change_symbols)
                existing = merged.get(hit.chunk.id)
                if existing is None or hit.score > existing[0].score:
                    merged[hit.chunk.id] = (hit, ctype)

        ranked = sorted(
            merged.values(), key=lambda pair: pair[0].score, reverse=True
        )[: self._total_limit]

        chunks = [
            CodeChunkContext(
                file=hit.chunk.file_path,
                content=hit.chunk.content,
                chunk_type=hit.chunk.chunk_type,
                relevance_score=hit.score,
                context_type=ctype,
            )
            for hit, ctype in ranked
        ]

        return ReviewContext(
            changes=list(changes),
            retrieved_chunks=chunks,
            commit_message=commit_message,
        )


# --------------------------- helpers ---------------------------------


def _symbols_in(text: str) -> Iterable[str]:
    for pat in _DEF_PATTERNS:
        yield from pat.findall(text)


def _calls_in(text: str) -> Iterable[str]:
    for pat in _CALL_PATTERNS:
        for m in pat.findall(text):
            # Skip Python keywords / builtins that look like calls but
            # add no useful retrieval signal.
            if m in {
                "if", "for", "while", "return", "yield", "print",
                "len", "range", "int", "str", "list", "dict",
                "set", "type", "isinstance", "super", "self",
            }:
                continue
            yield m


def _extract_queries(changes: list[CodeChange]) -> Iterable[str]:
    """Yield unique retrieval queries derived from the changed code.

    For each CodeChange we emit:
      - one query per discovered definition (function/class/method name)
      - one query per call site (so we can pull in the *callee* def)
    Empty content blocks contribute nothing.
    """
    seen: set[str] = set()
    for change in changes:
        for symbol in _symbols_in(change.content):
            if symbol and symbol not in seen:
                seen.add(symbol)
                yield symbol
        for symbol in _calls_in(change.content):
            if symbol and symbol not in seen:
                seen.add(symbol)
                yield symbol


def _classify(
    hit: RetrievalResult,
    change_files: set[str],
    change_symbols: set[str],
) -> ContextType:
    """Tag a hit with how it relates to the diff under review."""
    file_path = hit.chunk.file_path or ""
    if any(frag in file_path for frag in _TEST_PATH_FRAGMENTS):
        return "related_test"
    if change_symbols & set(hit.chunk.symbol_names):
        # Same name as a changed symbol → likely the interface definition.
        return "interface"
    if file_path in change_files:
        return "callee"
    return "caller"
