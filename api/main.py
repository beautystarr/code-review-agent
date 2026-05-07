"""
FastAPI app entry point for v0.2.

Run with: uv run uvicorn api.main:app --reload --port 8000
"""
from __future__ import annotations

import logging

from dotenv import load_dotenv
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from api.routes import index, review, stream

load_dotenv()
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    datefmt="%H:%M:%S",
)


def create_app() -> FastAPI:
    app = FastAPI(title="code-review-mas API", version="0.4.0")

    # The React dev server runs on localhost:5173 (per CLAUDE.md).
    # Loose CORS is fine for v0.2 because there's no auth and no
    # persistence; tighten when those land.
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.get("/healthz")
    async def healthz() -> dict[str, str]:
        return {"status": "ok"}

    app.include_router(review.router)
    app.include_router(stream.router)
    app.include_router(index.router)
    return app


app = create_app()
