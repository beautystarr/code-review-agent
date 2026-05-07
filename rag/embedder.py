"""Zhipu embedding-3 client.

A thin async wrapper around the BigModel embedding endpoint. The endpoint
is OpenAI-compatible (POST {base_url} with {"model": ..., "input": [...]})
and returns ``{"data": [{"embedding": [...]}, ...]}``.

Configuration comes from the .env (loaded by api/main.py and core/main.py):
- ANTHROPIC_API_KEY            — reused as the BigModel key (single key, single vendor)
- zhipu_embedding_base_url     — full URL, e.g. https://open.bigmodel.cn/api/paas/v4/embeddings
- embeddings_model             — defaults to "embedding-3"

The Embedder is intentionally LLM-free in spirit: it produces vectors,
not review feedback. It is only called by the Indexer (offline) and the
Retriever (online) — never by an Agent.
"""
from __future__ import annotations

import os
from typing import Optional, Sequence

import httpx


class EmbedderError(RuntimeError):
    """Raised when the embedding endpoint cannot be reached or parsed."""


class Embedder:
    # Zhipu embedding-3 rejects inputs above ~3K tokens with HTTP 400
    # (code 1210). 4000 chars is a safe character-side approximation that
    # avoids the per-input limit while keeping enough content to be
    # discriminating for code chunks.
    MAX_INPUT_CHARS = 4000

    def __init__(
        self,
        api_key: Optional[str] = None,
        base_url: Optional[str] = None,
        model: Optional[str] = None,
        timeout: float = 60.0,
        client: Optional[httpx.AsyncClient] = None,
    ) -> None:
        self._api_key = api_key or os.getenv("ANTHROPIC_API_KEY", "")
        self._base_url = (
            base_url
            or os.getenv("zhipu_embedding_base_url")
            or "https://open.bigmodel.cn/api/paas/v4/embeddings"
        )
        self._model = model or os.getenv("embeddings_model", "embedding-3")
        self._timeout = timeout
        self._client = client
        self._owns_client = client is None

    async def aclose(self) -> None:
        if self._owns_client and self._client is not None:
            await self._client.aclose()

    async def embed(self, texts: Sequence[str]) -> list[list[float]]:
        """Embed a batch of texts and return one float vector per input.

        The endpoint accepts an array of strings up to its server-side
        limit; callers chunk if they need to stay under it.
        """
        if not texts:
            return []
        if not self._api_key:
            raise EmbedderError(
                "embedder: missing API key (set ANTHROPIC_API_KEY in .env)"
            )

        client = self._client
        if client is None:
            client = httpx.AsyncClient(timeout=self._timeout)
            self._client = client

        truncated = [
            t[: self.MAX_INPUT_CHARS] if len(t) > self.MAX_INPUT_CHARS else t
            for t in texts
        ]

        try:
            resp = await client.post(
                self._base_url,
                headers={
                    "Authorization": f"Bearer {self._api_key}",
                    "Content-Type": "application/json",
                },
                json={"model": self._model, "input": truncated},
            )
        except httpx.HTTPError as exc:
            raise EmbedderError(f"network error calling {self._base_url}: {exc}") from exc

        if resp.status_code >= 400:
            raise EmbedderError(
                f"embedding endpoint returned HTTP {resp.status_code}: {resp.text[:200]}"
            )

        try:
            payload = resp.json()
        except ValueError as exc:
            raise EmbedderError(f"embedding response not JSON: {exc}") from exc

        data = payload.get("data") if isinstance(payload, dict) else None
        if not isinstance(data, list):
            raise EmbedderError(f"embedding response missing 'data' list: {payload!r}")

        vectors: list[list[float]] = []
        for i, item in enumerate(data):
            if not isinstance(item, dict):
                raise EmbedderError(f"embedding[{i}] not an object: {item!r}")
            vec = item.get("embedding")
            if not isinstance(vec, list) or not all(isinstance(x, (int, float)) for x in vec):
                raise EmbedderError(f"embedding[{i}] missing valid 'embedding' list")
            vectors.append([float(x) for x in vec])

        if len(vectors) != len(texts):
            raise EmbedderError(
                f"embedder returned {len(vectors)} vectors for {len(texts)} inputs"
            )
        return vectors

    async def dimension(self) -> int:
        """Probe the endpoint to learn the model's vector dimension."""
        sample = await self.embed(["dimension probe"])
        return len(sample[0])
