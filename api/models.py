"""
HTTP/SSE wire models for the v0.2 API.

The API layer's only job is protocol translation. Business types
(CodeChange / ReviewIssue / ReviewResult) live in core/schemas.py and
are reused here — we do not redefine the issue shape on the wire.
"""
from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, model_validator

from core.schemas import ReviewIssue

# Names of the agents the API exposes. Keep aligned with the
# concrete BaseAgent.name values in core/agents/*.
AgentName = Literal[
    "logic", "security", "performance", "style", "test", "impact"
]

ALL_AGENTS: tuple[AgentName, ...] = (
    "logic",
    "security",
    "performance",
    "style",
    "test",
    "impact",
)

ProgressStatus = Literal["running", "completed", "failed"]
IndexJobStatus = Literal["pending", "running", "completed", "failed"]


class ReviewRequest(BaseModel):
    """POST /review body.

    Exactly one of ``diff`` or ``github_pr_url`` must be supplied. The
    URL form is the v0.3 addition; the route layer fetches the diff via
    :func:`core.parser.github_parser.fetch_pr_diff` before parsing.
    """

    model_config = ConfigDict(extra="forbid")

    diff: Optional[str] = Field(
        default=None,
        min_length=1,
        description="Unified diff text. Mutually exclusive with github_pr_url.",
    )
    github_pr_url: Optional[str] = Field(
        default=None,
        min_length=1,
        description=(
            "Public GitHub PR URL "
            "(e.g. https://github.com/owner/repo/pull/123). "
            "Mutually exclusive with diff."
        ),
    )
    agents: list[AgentName] = Field(
        default_factory=lambda: list(ALL_AGENTS),
        description="Subset of agents to run. Defaults to all 6.",
    )
    # v0.4 RAG additions — all optional, all default to v0.2 behaviour.
    commit_message: str = Field(
        default="",
        description="Optional commit message; injected into Agent prompts.",
    )
    repo_index_id: Optional[str] = Field(
        default=None,
        description=(
            "Milvus collection name returned by POST /index. Required when "
            "use_rag=True."
        ),
    )
    use_rag: bool = Field(
        default=False,
        description=(
            "When true, the orchestrator builds a ReviewContext from the "
            "given repo_index_id; when false, behaviour matches v0.2 exactly."
        ),
    )

    @model_validator(mode="after")
    def _exactly_one_source(self) -> "ReviewRequest":
        if bool(self.diff) == bool(self.github_pr_url):
            raise ValueError(
                "exactly one of 'diff' or 'github_pr_url' is required"
            )
        if self.use_rag and not self.repo_index_id:
            raise ValueError(
                "use_rag=True requires repo_index_id "
                "(create one with POST /index)"
            )
        return self


class IndexRequest(BaseModel):
    """POST /index body — async build of a RAG index for a local repo path."""

    model_config = ConfigDict(extra="forbid")

    repo_path: str = Field(
        ...,
        min_length=1,
        description="Absolute or relative local path to the repository to index.",
    )
    collection_name: Optional[str] = Field(
        default=None,
        description="Override the auto-derived Milvus collection name.",
    )


class IndexResponse(BaseModel):
    """POST /index response — handle for the build job."""

    index_id: str
    collection_name: str
    status: IndexJobStatus


class IndexStatusResponse(BaseModel):
    """GET /index/{index_id}/status response."""

    index_id: str
    collection_name: str
    status: IndexJobStatus
    files_scanned: int = 0
    files_chunked: int = 0
    chunks_indexed: int = 0
    error: Optional[str] = None


class CollectionInfo(BaseModel):
    """One entry in GET /index/collections."""

    collection_name: str
    chunk_count: int


class CollectionsResponse(BaseModel):
    """GET /index/collections response."""

    collections: list[CollectionInfo]


class ReviewResponse(BaseModel):
    """POST /review response."""

    task_id: str
    rag_active: bool = False


class ProgressEvent(BaseModel):
    """SSE event=progress payload — one per agent completion."""

    agent_name: str
    status: ProgressStatus
    issues_count: int = 0
    duration_ms: int = 0
    error: Optional[str] = None


class CompleteEvent(BaseModel):
    """SSE event=complete payload — final aggregated report."""

    issues: list[ReviewIssue]
    full_report: str
    failed_agents: list[str] = Field(default_factory=list)
