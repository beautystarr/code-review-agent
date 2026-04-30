"""
Aggregator: merge issues from multiple agents into one ranked list.

Input  : list[ReviewResult | BaseException]
Output : list[ReviewIssue], deduplicated and sorted.

Why exceptions are accepted in the input:
The architecture rule "单 Agent 失败不阻塞其他 Agent" means the
ParallelOrchestrator (TASK-102) calls `asyncio.gather(return_exceptions=True)`
and may hand the Aggregator a mixed list. The Aggregator silently skips
exceptions; surfacing failures to the user is the Reporter / API layer's job.

Dedup key   : (file, line, normalized_message)
Tiebreak    : higher severity wins on collision (critical > warning > suggestion)
Sort order  : severity → file → line
"""
from __future__ import annotations

from core.schemas import ReviewIssue, ReviewResult

_SEVERITY_RANK: dict[str, int] = {
    "critical": 0,
    "warning": 1,
    "suggestion": 2,
}


def _normalize_message(message: str) -> str:
    return " ".join(message.lower().split())


def _dedup_key(issue: ReviewIssue) -> tuple[str, int, str]:
    return (issue.file, issue.line, _normalize_message(issue.message))


def aggregate(
    results: list[ReviewResult | BaseException],
) -> list[ReviewIssue]:
    """
    Merge issues across agent results.

    Args:
        results: Outputs from one or more agents. Items that are
            BaseException instances are skipped.

    Returns:
        Deduplicated, sorted list of ReviewIssue. Order is stable for
        identical inputs.
    """
    chosen: dict[tuple[str, int, str], ReviewIssue] = {}

    for r in results:
        if isinstance(r, BaseException):
            continue
        for issue in r.issues:
            key = _dedup_key(issue)
            existing = chosen.get(key)
            if existing is None:
                chosen[key] = issue
                continue
            if _SEVERITY_RANK[issue.severity] < _SEVERITY_RANK[existing.severity]:
                chosen[key] = issue

    return sorted(
        chosen.values(),
        key=lambda i: (_SEVERITY_RANK[i.severity], i.file, i.line),
    )
