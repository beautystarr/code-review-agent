"""Shared user-prompt formatter for v0.4 Agents.

Centralises the v0.4 prompt structure so all 6 Agents emit the same
sections in the same order:

    ## Retrieved Context (relevant code from the repo, optional)
    ...

    ## Commit Message (optional)
    ...

    ## Diff Changes
    ...

When ``context`` is None or has no retrieved chunks / commit message, the
optional sections are omitted entirely — keeping behaviour byte-for-byte
identical to v0.2 (per CLAUDE.md DoD).
"""
from __future__ import annotations

from typing import Optional

from core.schemas import CodeChange, CodeChunkContext, ReviewContext

_CONTEXT_TYPE_LABEL = {
    "caller": "caller",
    "callee": "callee",
    "interface": "interface definition",
    "related_test": "related test",
}


def _format_changes(changes: list[CodeChange]) -> str:
    blocks: list[str] = []
    for c in changes:
        blocks.append(
            f"### {c.file} (lines {c.start_line}-{c.end_line})\n"
            f"```\n{c.content}\n```"
        )
    return "\n\n".join(blocks)


def _format_chunks(chunks: list[CodeChunkContext]) -> str:
    blocks: list[str] = []
    for chunk in chunks:
        label = _CONTEXT_TYPE_LABEL.get(chunk.context_type, chunk.context_type)
        blocks.append(
            f"### [{label}] {chunk.file} ({chunk.chunk_type})\n"
            f"```\n{chunk.content.rstrip()}\n```"
        )
    return "\n\n".join(blocks)


def format_user_prompt(
    changes: list[CodeChange],
    context: Optional[ReviewContext] = None,
) -> str:
    """Render the user-prompt body sent to every v0.4 Agent.

    ``context=None`` produces the same string the v0.2 agents produced —
    just the diff changes — so we never accidentally regress callers
    that opt out of RAG.
    """
    sections: list[str] = []

    if context is not None and context.retrieved_chunks:
        sections.append(
            "## Retrieved Context（相关上下文代码）\n\n"
            + _format_chunks(context.retrieved_chunks)
        )

    commit_msg = (context.commit_message.strip() if context else "")
    if commit_msg:
        sections.append(f"## Commit Message\n\n{commit_msg}")

    sections.append("## Diff Changes\n\n" + _format_changes(changes))
    return "\n\n".join(sections)
