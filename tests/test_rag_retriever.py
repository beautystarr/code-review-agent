"""End-to-end retriever test (Milvus Lite + stub embedder).

Indexes a tiny synthetic repo, runs a hybrid query, and checks the
retriever returns the expected chunks. Also asserts the project rule
that retrieval failures degrade silently.
"""
from __future__ import annotations

import asyncio
import textwrap
from pathlib import Path

from rag.embedder import Embedder
from rag.indexer import build_index
from rag.retriever import Retriever


class _StubEmbedder(Embedder):
    def __init__(self, dim: int = 8) -> None:
        self._dim = dim
        self._owns_client = False
        self._client = None

    async def embed(self, texts):  # type: ignore[override]
        out = []
        for t in texts:
            v = [0.0] * self._dim
            for i, ch in enumerate(t.encode("utf-8")):
                v[i % self._dim] += float(ch) / 255.0
            out.append(v)
        return out

    async def aclose(self):  # type: ignore[override]
        return None


def _write_repo(root: Path) -> None:
    (root / "billing").mkdir()
    (root / "billing" / "payment.py").write_text(
        textwrap.dedent(
            """
            def process_payment(amount, account):
                if amount <= 0:
                    raise ValueError("amount must be positive")
                return charge_account(account, amount)

            def charge_account(account, amount):
                account.balance -= amount
                return account.balance
            """
        ).strip()
        + "\n",
        encoding="utf-8",
    )
    (root / "auth").mkdir()
    (root / "auth" / "login.py").write_text(
        textwrap.dedent(
            """
            def login(user, password):
                if not validate_user(user):
                    return False
                return True

            def validate_user(user):
                return bool(user)
            """
        ).strip()
        + "\n",
        encoding="utf-8",
    )


def _index(tmp_path: Path) -> str:
    _write_repo(tmp_path)
    asyncio.run(
        build_index(
            tmp_path,
            milvus_uri=str(tmp_path / "milvus.db"),
            collection_name="t_repo",
            embedder=_StubEmbedder(dim=8),
            batch_size=8,
        )
    )
    return str(tmp_path / "milvus.db")


def test_retriever_returns_relevant_chunks(tmp_path: Path) -> None:
    uri = _index(tmp_path)
    retriever = Retriever(
        collection_name="t_repo",
        milvus_uri=uri,
        embedder=_StubEmbedder(dim=8),
    )
    try:
        ctx = asyncio.run(retriever.search("process_payment account", top_k=5))
    finally:
        asyncio.run(retriever.aclose())

    assert len(ctx.results) > 0
    files = {r.chunk.file_path for r in ctx.results}
    # The BM25 layer should bias toward payment.py since the query terms
    # appear there but not in auth/login.py.
    assert any(f.endswith("payment.py") for f in files)


def test_retriever_degrades_on_missing_collection(tmp_path: Path) -> None:
    """Per CLAUDE.md, retrieval must never raise into the main flow."""
    retriever = Retriever(
        collection_name="does_not_exist",
        milvus_uri=str(tmp_path / "milvus.db"),
        embedder=_StubEmbedder(dim=8),
    )
    try:
        ctx = asyncio.run(retriever.search("hello world", top_k=3))
    finally:
        asyncio.run(retriever.aclose())

    assert ctx.results == []
    assert ctx.query == "hello world"


def test_retriever_empty_query_returns_empty(tmp_path: Path) -> None:
    retriever = Retriever(
        collection_name="anything",
        milvus_uri=str(tmp_path / "milvus.db"),
        embedder=_StubEmbedder(dim=8),
    )
    try:
        ctx = asyncio.run(retriever.search("   ", top_k=3))
    finally:
        asyncio.run(retriever.aclose())
    assert ctx.results == []
