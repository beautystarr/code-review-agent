"""
Unit tests for the Aggregator.

Covers:
1. Empty input → empty output.
2. Single result → its issues sorted.
3. Sort order: critical < warning < suggestion, then by file, then by line.
4. Dedup across agents on (file, line, normalized message).
5. On dedup collision, the higher-severity issue wins.
6. BaseException entries are silently skipped.
"""
from __future__ import annotations

from core.agents.aggregator import aggregate
from core.schemas import ReviewIssue, ReviewResult


def _issue(
    severity: str,
    file: str,
    line: int,
    message: str,
    suggestion: str = "fix it",
) -> ReviewIssue:
    return ReviewIssue(
        severity=severity,  # type: ignore[arg-type]
        file=file,
        line=line,
        message=message,
        suggestion=suggestion,
    )


def _result(agent: str, issues: list[ReviewIssue]) -> ReviewResult:
    return ReviewResult(agent_name=agent, issues=issues, duration_ms=0)


def test_empty_input_returns_empty_list() -> None:
    assert aggregate([]) == []


def test_all_exceptions_returns_empty_list() -> None:
    assert aggregate([RuntimeError("boom"), TimeoutError("slow")]) == []


def test_single_result_sorted_by_severity_then_file_then_line() -> None:
    issues = [
        _issue("suggestion", "b.py", 5, "rename"),
        _issue("critical", "a.py", 30, "null deref"),
        _issue("warning", "a.py", 10, "broad except"),
        _issue("critical", "a.py", 12, "off by one"),
    ]
    out = aggregate([_result("logic", issues)])

    severities = [i.severity for i in out]
    assert severities == ["critical", "critical", "warning", "suggestion"]
    # within same severity, file then line
    assert (out[0].file, out[0].line) == ("a.py", 12)
    assert (out[1].file, out[1].line) == ("a.py", 30)


def test_dedup_across_agents_same_file_line_message() -> None:
    a = _issue("warning", "src/x.py", 10, "Possible null deref")
    # different agent, same finding (case + whitespace differ)
    b = _issue("warning", "src/x.py", 10, "possible  null  deref")
    out = aggregate([_result("logic", [a]), _result("security", [b])])

    assert len(out) == 1


def test_dedup_keeps_higher_severity() -> None:
    low = _issue("suggestion", "src/x.py", 10, "input not validated")
    high = _issue("critical", "src/x.py", 10, "input not validated")
    out = aggregate([_result("style", [low]), _result("security", [high])])

    assert len(out) == 1
    assert out[0].severity == "critical"


def test_distinct_issues_kept_separately() -> None:
    a = _issue("critical", "src/x.py", 10, "null deref")
    b = _issue("critical", "src/x.py", 11, "null deref")  # different line
    c = _issue("critical", "src/y.py", 10, "null deref")  # different file
    out = aggregate([_result("logic", [a, b, c])])
    assert len(out) == 3


def test_exceptions_mixed_with_results_are_skipped() -> None:
    issues = [_issue("critical", "src/x.py", 1, "leak")]
    out = aggregate(
        [
            RuntimeError("agent crashed"),
            _result("logic", issues),
            TimeoutError("agent timeout"),
        ]
    )
    assert len(out) == 1
    assert out[0].message == "leak"
