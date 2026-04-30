"""
Markdown report builder for v0.1.

Renders a list of ReviewResult into a human-readable Markdown report.
"""
from core.schemas import ReviewResult, Severity


SEVERITY_EMOJI: dict[Severity, str] = {
    "critical": "🔴",
    "warning": "🟡",
    "suggestion": "🔵",
}

SEVERITY_ORDER: dict[Severity, int] = {
    "critical": 0,
    "warning": 1,
    "suggestion": 2,
}


def build_markdown_report(results: list[ReviewResult]) -> str:
    """
    把多个 Agent 的 ReviewResult 渲染为 Markdown。

    Args:
        results: SerialOrchestrator 的输出。

    Returns:
        完整的 Markdown 字符串。
    """
    lines: list[str] = []

    # ===== 标题 =====
    lines.append("# Code Review Report")
    lines.append("")

    # ===== 总览 =====
    total_issues = sum(len(r.issues) for r in results)
    total_duration = sum(r.duration_ms for r in results)

    counts: dict[Severity, int] = {"critical": 0, "warning": 0, "suggestion": 0}
    for r in results:
        for issue in r.issues:
            counts[issue.severity] += 1

    lines.append("## 📊 总览")
    lines.append("")
    lines.append(f"- Agent 数量:{len(results)}")
    lines.append(f"- 发现问题:{total_issues} 条")
    lines.append(
        f"  - 🔴 Critical: {counts['critical']}  "
        f"🟡 Warning: {counts['warning']}  "
        f"🔵 Suggestion: {counts['suggestion']}"
    )
    lines.append(f"- 总耗时:{total_duration} ms")
    lines.append("")

    # ===== 按 Agent 分组 =====
    for result in results:
        lines.append(f"## Agent: `{result.agent_name}`")
        lines.append("")
        lines.append(f"_耗时 {result.duration_ms} ms,共 {len(result.issues)} 条发现_")
        lines.append("")

        if not result.issues:
            lines.append("✅ 未发现问题。")
            lines.append("")
            continue

        # 按严重级别排序
        sorted_issues = sorted(
            result.issues,
            key=lambda i: SEVERITY_ORDER[i.severity],
        )

        for issue in sorted_issues:
            emoji = SEVERITY_EMOJI[issue.severity]
            lines.append(f"### {emoji} [{issue.severity.upper()}] {issue.file}:{issue.line}")
            lines.append("")
            lines.append(f"**问题:** {issue.message}")
            lines.append("")
            lines.append(f"**建议:** {issue.suggestion}")
            lines.append("")

    return "\n".join(lines)