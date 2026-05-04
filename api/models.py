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
AgentName = Literal["logic", "security", "performance", "style", "test"]

ALL_AGENTS: tuple[AgentName, ...] = (
    "logic",
    "security",
    "performance",
    "style",
    "test",
)

ProgressStatus = Literal["running", "completed", "failed"]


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
        description="Subset of agents to run. Defaults to all 5.",
    )

    @model_validator(mode="after")
    def _exactly_one_source(self) -> "ReviewRequest":
        if bool(self.diff) == bool(self.github_pr_url):
            raise ValueError(
                "exactly one of 'diff' or 'github_pr_url' is required"
            )
        return self


class ReviewResponse(BaseModel):
    """POST /review response."""

    task_id: str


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
