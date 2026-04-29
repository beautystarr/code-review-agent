"""
Diff parser for unified diff files.

Reads a unified diff text file and produces a list of CodeChange records,
one per hunk. Does not read git history and does not call any LLM.
"""

from pathlib import Path

from unidiff import PatchSet

from core.schemas import CodeChange


def parse_diff(diff_path: str) -> list[CodeChange]:
    """
    Parse a unified diff file into a list of CodeChange records.

    Args:
        diff_path: Path to a unified diff text file (e.g. produced by
            ``git diff``).

    Returns:
        One CodeChange per hunk that has post-change lines. The hunk's
        post-change view (added + context lines) becomes the CodeChange
        content; line numbers are taken from the new (target) side.

        Pure-deletion hunks have no post-change content, so they are
        skipped — CodeChange describes the new-state code under review.

    Raises:
        FileNotFoundError: when diff_path does not point to a regular file.
        UnicodeDecodeError: when the file is not valid UTF-8.
    """
    path = Path(diff_path)
    if not path.is_file():
        raise FileNotFoundError(f"diff file not found: {diff_path}")

    text = path.read_text(encoding="utf-8")
    patch_set = PatchSet(text)

    changes: list[CodeChange] = []
    for patched_file in patch_set:
        file_path = patched_file.path
        for hunk in patched_file:
            kept_lines = [line for line in hunk if not line.is_removed]
            if not kept_lines:
                continue

            start_line = kept_lines[0].target_line_no
            end_line = kept_lines[-1].target_line_no
            content = "".join(line.value for line in kept_lines)

            changes.append(
                CodeChange(
                    file=file_path,
                    start_line=start_line,
                    end_line=end_line,
                    content=content,
                )
            )

    return changes
