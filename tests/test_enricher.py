"""ContextEnricher tests.

Uses a fake Retriever so we can hand-craft retrieval hits and assert
the enricher's classification + dedup logic without spinning up Milvus.
"""
from __future__ import annotations

import asyncio

from core.context.enricher import ContextEnricher
from core.schemas import CodeChange, ReviewContext
from rag.schemas import CodeChunk, RetrievalContext, RetrievalResult


def _hit(
    *,
    chunk_id: str,
    file_path: str,
    symbols: list[str],
    score: float,
    chunk_type: str = "function",
) -> RetrievalResult:
    return RetrievalResult(
        chunk=CodeChunk(
            id=chunk_id,
            file_path=file_path,
            start_line=1,
            end_line=10,
            chunk_type=chunk_type,  # type: ignore[arg-type]
            symbol_names=symbols,
            content=f"# stub for {chunk_id}\n",
        ),
        score=score,
    )


class _FakeRetriever:
    """Records queries and returns canned hits per query."""

    def __init__(self, hits_by_query: dict[str, list[RetrievalResult]]) -> None:
        self._hits = hits_by_query
        self.calls: list[tuple[str, int]] = []

    async def search(self, query: str, top_k: int = 5) -> RetrievalContext:
        self.calls.append((query, top_k))
        return RetrievalContext(query=query, results=self._hits.get(query, []))

    async def aclose(self) -> None:
        return None


def _change(content: str, file: str = "src/billing/payment.py") -> CodeChange:
    return CodeChange(
        file=file,
        start_line=10,
        end_line=10 + content.count("\n"),
        content=content,
    )


def test_no_retriever_returns_empty_chunks() -> None:
    enricher = ContextEnricher(retriever=None)
    changes = [_change("def process_payment():\n    pass\n")]

    ctx = asyncio.run(enricher.enrich(changes, commit_message="msg"))

    assert isinstance(ctx, ReviewContext)
    assert ctx.changes == changes
    assert ctx.retrieved_chunks == []
    assert ctx.commit_message == "msg"


def test_enrich_classifies_hits_by_file_and_symbol() -> None:
    """File matches → callee, symbol matches → interface, else → caller."""
    fake = _FakeRetriever(
        {
            "process_payment": [
                # Same file as the change → callee.
                _hit(
                    chunk_id="payment.py:1-5",
                    file_path="src/billing/payment.py",
                    symbols=["helper"],
                    score=0.9,
                ),
                # Same symbol name as the changed function → interface.
                _hit(
                    chunk_id="other.py:30-60",
                    file_path="src/api/other.py",
                    symbols=["process_payment"],
                    score=0.7,
                ),
                # Neither → caller.
                _hit(
                    chunk_id="cli.py:1-20",
                    file_path="src/cli.py",
                    symbols=["main"],
                    score=0.5,
                ),
            ]
        }
    )
    enricher = ContextEnricher(retriever=fake, total_limit=10)  # type: ignore[arg-type]

    changes = [_change("def process_payment(amount):\n    return amount\n")]
    ctx = asyncio.run(enricher.enrich(changes))

    types = {c.file: c.context_type for c in ctx.retrieved_chunks}
    assert types["src/billing/payment.py"] == "callee"
    assert types["src/api/other.py"] == "interface"
    assert types["src/cli.py"] == "caller"
    assert all(c.relevance_score > 0 for c in ctx.retrieved_chunks)


def test_enrich_marks_test_files_as_related_test() -> None:
    fake = _FakeRetriever(
        {
            "process_payment": [
                _hit(
                    chunk_id="t.py:1-5",
                    file_path="tests/test_payment.py",
                    symbols=["test_payment"],
                    score=0.6,
                ),
            ]
        }
    )
    enricher = ContextEnricher(retriever=fake)  # type: ignore[arg-type]
    changes = [_change("def process_payment():\n    pass\n")]

    ctx = asyncio.run(enricher.enrich(changes))

    assert len(ctx.retrieved_chunks) == 1
    assert ctx.retrieved_chunks[0].context_type == "related_test"


def test_enrich_dedupes_same_chunk_keeps_highest_score() -> None:
    same_chunk_low = _hit(
        chunk_id="dup.py:1-5",
        file_path="src/foo.py",
        symbols=["dup"],
        score=0.3,
    )
    same_chunk_high = _hit(
        chunk_id="dup.py:1-5",
        file_path="src/foo.py",
        symbols=["dup"],
        score=0.9,
    )
    fake = _FakeRetriever(
        {
            "process_payment": [same_chunk_low],
            "charge_account": [same_chunk_high],
        }
    )
    enricher = ContextEnricher(retriever=fake)  # type: ignore[arg-type]

    # Two function symbols → enricher emits 2 distinct queries.
    changes = [
        _change(
            "def process_payment():\n"
            "    return charge_account()\n"
        )
    ]
    ctx = asyncio.run(enricher.enrich(changes))

    assert len(ctx.retrieved_chunks) == 1
    assert ctx.retrieved_chunks[0].relevance_score == 0.9


def test_enrich_caps_total_limit() -> None:
    hits = [
        _hit(chunk_id=f"f{i}.py:1-5", file_path=f"src/f{i}.py", symbols=[], score=0.5 - i * 0.01)
        for i in range(10)
    ]
    fake = _FakeRetriever({"foo": hits})
    enricher = ContextEnricher(retriever=fake, total_limit=3)  # type: ignore[arg-type]

    changes = [_change("def foo():\n    pass\n")]
    ctx = asyncio.run(enricher.enrich(changes))
    assert len(ctx.retrieved_chunks) == 3


def test_enrich_silently_degrades_when_retriever_raises() -> None:
    """Per CLAUDE.md, retrieval errors must not bubble up to Agents."""

    class _ExplodingRetriever:
        async def search(self, query: str, top_k: int = 5) -> RetrievalContext:
            raise RuntimeError("boom")

    enricher = ContextEnricher(retriever=_ExplodingRetriever())  # type: ignore[arg-type]
    changes = [_change("def boom():\n    pass\n")]

    ctx = asyncio.run(enricher.enrich(changes, commit_message="msg"))

    assert ctx.retrieved_chunks == []
    assert ctx.changes == changes
    assert ctx.commit_message == "msg"


def test_enrich_emits_queries_for_calls_too() -> None:
    """If diff calls foo(), enricher should retrieve foo's definition."""
    fake = _FakeRetriever(
        {
            "process_payment": [],
            "charge_account": [
                _hit(
                    chunk_id="charge.py:1-5",
                    file_path="src/billing/charge.py",
                    symbols=["charge_account"],
                    score=0.8,
                ),
            ],
        }
    )
    enricher = ContextEnricher(retriever=fake)  # type: ignore[arg-type]
    changes = [
        _change(
            "def process_payment(amount):\n"
            "    return charge_account(amount)\n"
        )
    ]
    ctx = asyncio.run(enricher.enrich(changes))

    files = [c.file for c in ctx.retrieved_chunks]
    assert "src/billing/charge.py" in files
