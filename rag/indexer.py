"""Offline index builder for the RAG retriever.

Walks a repo, chunks every supported source file (Python / JS / TS / Go),
embeds each chunk with the Zhipu embedding-3 endpoint, and writes the
result into a Milvus Lite collection with both a dense vector field and
a BM25-derived sparse vector field.

CLI:
    uv run python -m rag.indexer --repo <path/to/repo>

The Indexer is a development tool: it never runs in the request path
(per CLAUDE.md). API code calls the Retriever, which assumes an
already-built collection.

Schema (one row per chunk):

    id               VARCHAR  PK
    file_path        VARCHAR
    start_line       INT64
    end_line         INT64
    chunk_type       VARCHAR
    symbol_names     VARCHAR  (comma-joined)
    content          VARCHAR  ENABLE_ANALYZER=True   ← BM25 input
    dense_vector     FLOAT_VECTOR(dim)
    sparse_vector    SPARSE_FLOAT_VECTOR             ← BM25 output

Hybrid search (BM25 + dense, RRF rerank) lives in rag/retriever.py.
"""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import logging
import os
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Optional

from dotenv import load_dotenv
from pymilvus import DataType, Function, FunctionType, MilvusClient

from rag.code_chunker import CodeChunker
from rag.embedder import Embedder
from rag.schemas import CodeChunk

logger = logging.getLogger(__name__)

# Files >1MB are almost certainly generated assets and not worth chunking.
_MAX_FILE_BYTES = 1_000_000

# Directory names we never descend into. Cheaper than .gitignore parsing
# and covers the noise that dominates a typical repo's file count.
_IGNORE_DIRS = frozenset(
    {
        ".git",
        ".hg",
        ".svn",
        "node_modules",
        ".venv",
        "venv",
        "__pycache__",
        "dist",
        "build",
        ".next",
        ".turbo",
        ".cache",
        ".pytest_cache",
        "milvus",
    }
)


@dataclass(frozen=True)
class IndexStats:
    files_scanned: int
    files_chunked: int
    chunks_indexed: int
    collection_name: str


def _default_milvus_uri() -> str:
    raw = os.getenv("milvus_host", "./milvus/milvus_love.db").strip()
    return raw


def _index_id_for_repo(repo_path: Path) -> str:
    """Derive a stable, filesystem-safe collection name from the repo path.

    Milvus collection names must match ``[A-Za-z_][A-Za-z0-9_]*`` so we
    hash the absolute path to avoid funky directory names breaking the
    create_collection call.
    """
    digest = hashlib.sha1(str(repo_path.resolve()).encode("utf-8")).hexdigest()[:12]
    return f"repo_{digest}"


def iter_source_files(repo_root: Path, chunker: CodeChunker) -> Iterable[Path]:
    """Yield every file under ``repo_root`` whose suffix the chunker supports."""
    for path in repo_root.rglob("*"):
        if not path.is_file():
            continue
        if any(part in _IGNORE_DIRS for part in path.parts):
            continue
        if path.stat().st_size > _MAX_FILE_BYTES:
            continue
        if chunker.detect_language(str(path)) is None:
            continue
        yield path


def _build_collection(client: MilvusClient, name: str, dim: int) -> None:
    """Create ``name`` with the v0.4 schema if it does not exist yet."""
    if client.has_collection(name):
        client.drop_collection(name)

    schema = client.create_schema(auto_id=False, enable_dynamic_field=False)
    schema.add_field("id", DataType.VARCHAR, is_primary=True, max_length=512)
    schema.add_field("file_path", DataType.VARCHAR, max_length=1024)
    schema.add_field("start_line", DataType.INT64)
    schema.add_field("end_line", DataType.INT64)
    schema.add_field("chunk_type", DataType.VARCHAR, max_length=32)
    schema.add_field("symbol_names", DataType.VARCHAR, max_length=2048)
    schema.add_field(
        "content",
        DataType.VARCHAR,
        max_length=65535,
        enable_analyzer=True,
    )
    schema.add_field("dense_vector", DataType.FLOAT_VECTOR, dim=dim)
    schema.add_field("sparse_vector", DataType.SPARSE_FLOAT_VECTOR)

    # BM25 function: Milvus computes the sparse vector from `content`
    # automatically on insert/search. No client-side sparse encoding.
    schema.add_function(
        Function(
            name="content_bm25",
            function_type=FunctionType.BM25,
            input_field_names=["content"],
            output_field_names=["sparse_vector"],
        )
    )

    index_params = client.prepare_index_params()
    # AUTOINDEX picks a sensible HNSW/FLAT under Milvus Lite without us
    # hand-tuning M / efConstruction.
    index_params.add_index(
        field_name="dense_vector",
        index_type="AUTOINDEX",
        metric_type="COSINE",
    )
    index_params.add_index(
        field_name="sparse_vector",
        index_type="SPARSE_INVERTED_INDEX",
        metric_type="BM25",
    )

    client.create_collection(
        collection_name=name,
        schema=schema,
        index_params=index_params,
    )


def _chunks_to_rows(
    chunks: list[CodeChunk], vectors: list[list[float]]
) -> list[dict]:
    rows: list[dict] = []
    for chunk, vec in zip(chunks, vectors):
        rows.append(
            {
                "id": chunk.id,
                "file_path": chunk.file_path,
                "start_line": chunk.start_line,
                "end_line": chunk.end_line,
                "chunk_type": chunk.chunk_type,
                "symbol_names": ",".join(chunk.symbol_names),
                # Truncate to the schema's max_length so we don't trip
                # Milvus's hard limit on a single oversize chunk.
                "content": chunk.content[:65000],
                "dense_vector": vec,
            }
        )
    return rows


async def build_index(
    repo_path: Path,
    *,
    milvus_uri: Optional[str] = None,
    collection_name: Optional[str] = None,
    embedder: Optional[Embedder] = None,
    batch_size: int = 32,
) -> IndexStats:
    """Build (or rebuild) the index for one repo.

    Returns stats so the caller / tests can assert how much was indexed.
    """
    repo_path = repo_path.resolve()
    if not repo_path.is_dir():
        raise FileNotFoundError(f"repo path is not a directory: {repo_path}")

    chunker = CodeChunker()
    embedder = embedder or Embedder()
    name = collection_name or _index_id_for_repo(repo_path)
    uri = milvus_uri or _default_milvus_uri()

    # Make sure the parent directory of the Milvus Lite file exists. The
    # default config keeps it at ./milvus/milvus_love.db relative to CWD.
    if not uri.startswith("http"):
        Path(uri).parent.mkdir(parents=True, exist_ok=True)

    client = MilvusClient(uri=uri)

    files_scanned = 0
    files_chunked = 0
    pending_chunks: list[CodeChunk] = []
    collection_built = False
    total_indexed = 0

    try:
        for file_path in iter_source_files(repo_path, chunker):
            files_scanned += 1
            chunks = chunker.chunk_file(file_path, repo_path)
            if not chunks:
                continue
            files_chunked += 1
            pending_chunks.extend(chunks)

            while len(pending_chunks) >= batch_size:
                batch = pending_chunks[:batch_size]
                pending_chunks = pending_chunks[batch_size:]
                vectors = await embedder.embed([c.content for c in batch])
                if not collection_built:
                    _build_collection(client, name, dim=len(vectors[0]))
                    collection_built = True
                client.insert(
                    collection_name=name,
                    data=_chunks_to_rows(batch, vectors),
                )
                total_indexed += len(batch)
                logger.info("indexed %d / total %d", len(batch), total_indexed)

        if pending_chunks:
            vectors = await embedder.embed([c.content for c in pending_chunks])
            if not collection_built:
                _build_collection(client, name, dim=len(vectors[0]))
                collection_built = True
            client.insert(
                collection_name=name,
                data=_chunks_to_rows(pending_chunks, vectors),
            )
            total_indexed += len(pending_chunks)
            logger.info("indexed %d / total %d", len(pending_chunks), total_indexed)

        if collection_built:
            client.flush(collection_name=name)
    finally:
        await embedder.aclose()
        client.close()

    return IndexStats(
        files_scanned=files_scanned,
        files_chunked=files_chunked,
        chunks_indexed=total_indexed,
        collection_name=name,
    )


def _cli_main(argv: Optional[list[str]] = None) -> int:
    load_dotenv()
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        datefmt="%H:%M:%S",
    )

    parser = argparse.ArgumentParser(
        prog="rag.indexer",
        description="Build a Milvus Lite RAG index for a source repository.",
    )
    parser.add_argument(
        "--repo",
        required=True,
        help="Path to the repo to index. Resolved relative to CWD.",
    )
    parser.add_argument(
        "--collection",
        default=None,
        help="Override the auto-derived collection name.",
    )
    parser.add_argument(
        "--milvus-uri",
        default=None,
        help="Override $milvus_host (Milvus Lite file path or remote URI).",
    )
    args = parser.parse_args(argv)

    repo_path = Path(args.repo).expanduser()

    stats = asyncio.run(
        build_index(
            repo_path,
            milvus_uri=args.milvus_uri,
            collection_name=args.collection,
        )
    )
    print(
        f"indexed {stats.chunks_indexed} chunks "
        f"from {stats.files_chunked}/{stats.files_scanned} files "
        f"into collection '{stats.collection_name}'"
    )
    return 0


if __name__ == "__main__":
    sys.exit(_cli_main())
