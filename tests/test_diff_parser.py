"""Tests for core.parser.diff_parser."""

from pathlib import Path

import pytest

from core.parser import parse_diff
from core.schemas import CodeChange

FIXTURES_DIR = Path(__file__).parent / "fixtures"


def _write(tmp_path: Path, name: str, body: str) -> str:
    """Write ``body`` to ``tmp_path/name`` and return its string path."""
    target = tmp_path / name
    target.write_text(body, encoding="utf-8")
    return str(target)


def test_parse_diff_single_file_single_hunk(tmp_path: Path) -> None:
    diff_text = (
        "diff --git a/foo.py b/foo.py\n"
        "index 1111111..2222222 100644\n"
        "--- a/foo.py\n"
        "+++ b/foo.py\n"
        "@@ -1,3 +1,4 @@\n"
        " def foo():\n"
        "-    return 1\n"
        "+    # bumped\n"
        "+    return 2\n"
        " \n"
    )
    path = _write(tmp_path, "single.diff", diff_text)

    changes = parse_diff(path)

    assert len(changes) == 1
    change = changes[0]
    assert isinstance(change, CodeChange)
    assert change.file == "foo.py"
    assert change.start_line == 1
    assert change.end_line == 4
    assert change.line_count() == 4
    assert "# bumped" in change.content
    assert "return 2" in change.content
    assert "return 1" not in change.content


def test_parse_diff_multi_file_fixture() -> None:
    """Uses tests/fixtures/sample.diff — two files, one hunk each."""
    changes = parse_diff(str(FIXTURES_DIR / "sample.diff"))

    assert len(changes) == 2
    assert all(isinstance(c, CodeChange) for c in changes)

    files = [c.file for c in changes]
    assert files == ["app/calculator.py", "app/utils.py"]

    calc, utils = changes

    assert calc.start_line == 1
    assert calc.end_line == 8
    assert "raise ValueError" in calc.content
    assert "if b == 0:" in calc.content

    assert utils.start_line == 10
    assert utils.end_line == 16
    assert "is_blank" in utils.content


def test_parse_diff_empty_file(tmp_path: Path) -> None:
    path = _write(tmp_path, "empty.diff", "")

    changes = parse_diff(path)

    assert changes == []


def test_parse_diff_missing_path_raises(tmp_path: Path) -> None:
    missing = tmp_path / "does_not_exist.diff"

    with pytest.raises(FileNotFoundError):
        parse_diff(str(missing))
