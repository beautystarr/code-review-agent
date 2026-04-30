"""
Prompt loader.

System prompts for all review agents live in `docs/prompts.md`.
Each H2 section (`## <agent_name>`) is a named prompt; this module
parses that file and exposes a single `load_prompt(name)` lookup.

Centralizing here enforces the project rule: agents must not hardcode
long prompts in code, and prompt edits show up as a tracked diff in
`docs/prompts.md`.
"""
from __future__ import annotations

from pathlib import Path

_PROMPTS_PATH = Path(__file__).resolve().parents[2] / "docs" / "prompts.md"


def _parse_sections(text: str) -> dict[str, str]:
    sections: dict[str, str] = {}
    current_name: str | None = None
    current_lines: list[str] = []
    for line in text.splitlines():
        if line.startswith("## "):
            if current_name is not None:
                sections[current_name] = "\n".join(current_lines).strip()
            current_name = line[3:].strip()
            current_lines = []
        elif current_name is not None:
            current_lines.append(line)
    if current_name is not None:
        sections[current_name] = "\n".join(current_lines).strip()
    return sections


def load_prompt(name: str, path: Path | None = None) -> str:
    """
    Load the system prompt for the given agent name.

    Args:
        name: Agent name, must match an H2 heading in docs/prompts.md
            (e.g. "logic", "security", "performance", "style", "test").
        path: Override the prompts file location. Tests inject this;
            production callers leave it unset.

    Raises:
        FileNotFoundError: prompts file does not exist.
        KeyError: no section with the given name.
        ValueError: section exists but is empty.
    """
    prompts_path = path if path is not None else _PROMPTS_PATH
    text = prompts_path.read_text(encoding="utf-8")
    sections = _parse_sections(text)
    if name not in sections:
        raise KeyError(
            f"prompt '{name}' not found in {prompts_path}; "
            f"known sections: {sorted(sections)}"
        )
    prompt = sections[name]
    if not prompt:
        raise ValueError(f"prompt '{name}' in {prompts_path} is empty")
    return prompt
