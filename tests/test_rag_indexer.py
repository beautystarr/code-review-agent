"""Indexer + chunker integration tests.

Uses Milvus Lite + a stub embedder so the test never hits the real
Zhipu endpoint. We run the full pipeline against a tiny synthetic
repo and assert that:
  - the chunker correctly splits Python / JS / TS / Go files;
  - the indexer creates a collection and inserts one row per chunk;
  - rows can be queried back with the expected fields.
"""
from __future__ import annotations

import asyncio
import textwrap
from pathlib import Path

import pytest
from pymilvus import MilvusClient

from rag.code_chunker import CodeChunker
from rag.embedder import Embedder
from rag.indexer import build_index, iter_source_files


class _StubEmbedder(Embedder):
    """Deterministic embedder so the test never calls a real endpoint."""

    def __init__(self, dim: int = 8) -> None:  # noqa: D401 — test stub
        # Skip parent __init__ on purpose: we never use httpx here.
        self._dim = dim
        self._owns_client = False
        self._client = None
        self.calls = 0

    async def embed(self, texts):  # type: ignore[override]
        self.calls += 1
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
    (root / "py").mkdir()
    (root / "js").mkdir()
    (root / "go").mkdir()
    (root / "node_modules").mkdir()  # should be skipped

    (root / "py" / "calc.py").write_text(
        textwrap.dedent(
            """
            def add(a, b):
                return a + b

            class Calculator:
                def divide(self, a, b):
                    if b == 0:
                        raise ValueError("zero")
                    return a / b
            """
        ).strip()
        + "\n",
        encoding="utf-8",
    )

    (root / "js" / "lib.js").write_text(
        textwrap.dedent(
            """
            function greet(name) {
                return `hi ${name}`;
            }
            class Greeter {
                hello() {
                    return greet("world");
                }
            }
            """
        ).strip()
        + "\n",
        encoding="utf-8",
    )

    (root / "go" / "main.go").write_text(
        textwrap.dedent(
            """
            package main

            type Server struct{}

            func (s *Server) Start() {}

            func main() {}
            """
        ).strip()
        + "\n",
        encoding="utf-8",
    )

    # Trash that shouldn't end up indexed.
    (root / "node_modules" / "junk.js").write_text(
        "function noop() {}\n", encoding="utf-8"
    )
    (root / "README.md").write_text("# nothing\n", encoding="utf-8")


def test_chunker_extracts_python_definitions(tmp_path: Path) -> None:
    chunker = CodeChunker()
    src = textwrap.dedent(
        """
        def foo():
            return 1

        class Bar:
            def baz(self):
                return 2
        """
    ).strip() + "\n"
    chunks = chunker.chunk_text("foo.py", src)

    types = [c.chunk_type for c in chunks]
    names = {c.symbol_names[0] for c in chunks if c.symbol_names}
    assert "function" in types
    assert "class" in types
    assert "function" in [c.chunk_type for c in chunks if "baz" in c.symbol_names]
    assert {"foo", "Bar", "baz"}.issubset(names)


def test_chunker_returns_empty_for_unsupported_language() -> None:
    chunker = CodeChunker()
    assert chunker.chunk_text("README.md", "# hi") == []


def test_iter_source_files_skips_ignored_dirs(tmp_path: Path) -> None:
    _write_repo(tmp_path)
    chunker = CodeChunker()
    paths = sorted(str(p.relative_to(tmp_path)) for p in iter_source_files(tmp_path, chunker))
    assert any(p.endswith("calc.py") for p in paths)
    assert any(p.endswith("lib.js") for p in paths)
    assert any(p.endswith("main.go") for p in paths)
    assert not any("node_modules" in p for p in paths)
    assert not any(p.endswith("README.md") for p in paths)


def test_build_index_creates_collection_and_rows(tmp_path: Path) -> None:
    _write_repo(tmp_path)
    milvus_path = tmp_path / "milvus.db"
    embedder = _StubEmbedder(dim=8)

    stats = asyncio.run(
        build_index(
            tmp_path,
            milvus_uri=str(milvus_path),
            collection_name="t_repo",
            embedder=embedder,
            batch_size=4,
        )
    )

    assert stats.files_chunked >= 3  # py + js + go
    assert stats.chunks_indexed > 0
    assert stats.collection_name == "t_repo"

    client = MilvusClient(uri=str(milvus_path))
    try:
        assert client.has_collection("t_repo")
        client.load_collection("t_repo")
        rows = client.query(
            collection_name="t_repo",
            filter='chunk_type != ""',
            output_fields=["id", "file_path", "chunk_type", "symbol_names"],
            limit=100,
        )
        assert len(rows) == stats.chunks_indexed
        files = {row["file_path"] for row in rows}
        assert any(f.endswith("calc.py") for f in files)
        assert any(f.endswith("lib.js") for f in files)
        assert any(f.endswith("main.go") for f in files)
    finally:
        client.close()


def test_build_index_rejects_non_directory(tmp_path: Path) -> None:
    bogus = tmp_path / "missing"
    with pytest.raises(FileNotFoundError):
        asyncio.run(build_index(bogus, milvus_uri=str(tmp_path / "m.db"), embedder=_StubEmbedder()))
