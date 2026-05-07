"""RAG module for v0.4: offline indexing + hybrid retrieval.

Public surface (re-exported for convenience):
- CodeChunk / RetrievalResult / RetrievalContext schemas
- CodeChunker — tree-sitter based AST chunker
- Embedder — Zhipu embedding-3 client
- Indexer — offline index builder (CLI: python -m rag.indexer)
- Retriever — Milvus hybrid (BM25 + dense, RRF rerank)

Per CLAUDE.md these components are only used by core/context/enricher.py.
"""
from rag.schemas import CodeChunk, RetrievalContext, RetrievalResult

__all__ = ["CodeChunk", "RetrievalResult", "RetrievalContext"]
