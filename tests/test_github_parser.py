"""Tests for core.parser.github_parser.

URL parsing is exercised exhaustively (positive + negative cases).
The HTTP layer is mocked through ``httpx.MockTransport`` so the suite
stays hermetic — no network, no API tokens, no rate limits.
"""

from __future__ import annotations

import asyncio

import httpx
import pytest

from core.parser.github_parser import (
    GitHubParserError,
    PRRef,
    fetch_pr_diff,
    parse_pr_url,
)


# --------------------------------------------------------------------------
# parse_pr_url
# --------------------------------------------------------------------------


def test_parse_pr_url_basic() -> None:
    assert parse_pr_url("https://github.com/owner/repo/pull/123") == PRRef(
        owner="owner", repo="repo", number=123
    )


def test_parse_pr_url_with_trailing_slash() -> None:
    assert parse_pr_url("https://github.com/owner/repo/pull/7/").number == 7


def test_parse_pr_url_with_files_subpage() -> None:
    # GitHub's web UI uses /files, /commits etc. — accept them.
    ref = parse_pr_url(
        "https://github.com/anthropics/claude-code/pull/42/files"
    )
    assert ref == PRRef(owner="anthropics", repo="claude-code", number=42)


def test_parse_pr_url_with_query_and_fragment() -> None:
    ref = parse_pr_url(
        "https://github.com/o/r/pull/9?diff=split#diff-abc"
    )
    assert ref == PRRef(owner="o", repo="r", number=9)


def test_parse_pr_url_http_scheme_allowed() -> None:
    assert parse_pr_url("http://github.com/o/r/pull/1").number == 1


def test_parse_pr_url_www_prefix_allowed() -> None:
    assert parse_pr_url("https://www.github.com/o/r/pull/2").number == 2


def test_parse_pr_url_strips_whitespace() -> None:
    ref = parse_pr_url("  https://github.com/o/r/pull/3  ")
    assert ref.number == 3


def test_parse_pr_url_dotted_repo_name() -> None:
    # Real-world repo names contain dots and dashes (e.g. ``next.js``).
    ref = parse_pr_url("https://github.com/vercel/next.js/pull/1000")
    assert ref == PRRef(owner="vercel", repo="next.js", number=1000)


def test_parse_pr_url_returns_diff_url() -> None:
    ref = parse_pr_url("https://github.com/o/r/pull/5")
    assert ref.diff_url == "https://github.com/o/r/pull/5.diff"


def test_parse_pr_url_diff_url_field_is_consistent() -> None:
    # Sanity check: the dataclass field used to actually fetch the diff
    # must point at the canonical .diff endpoint.
    assert (
        PRRef("owner", "repo", 88).diff_url
        == "https://github.com/owner/repo/pull/88.diff"
    )


@pytest.mark.parametrize(
    "bad_url",
    [
        "",
        "   ",
        "not a url",
        "github.com/o/r/pull/1",  # missing scheme
        "https://gitlab.com/o/r/pull/1",  # wrong host
        "https://github.com/owner/repo",  # no /pull
        "https://github.com/owner/repo/issues/1",  # issue, not PR
        "https://github.com/owner/repo/pull/abc",  # non-numeric
        "https://github.com/owner/repo/pull/",  # missing number
    ],
)
def test_parse_pr_url_rejects_invalid(bad_url: str) -> None:
    with pytest.raises(GitHubParserError):
        parse_pr_url(bad_url)


def test_parse_pr_url_rejects_non_string() -> None:
    with pytest.raises(GitHubParserError):
        parse_pr_url(None)  # type: ignore[arg-type]


# --------------------------------------------------------------------------
# fetch_pr_diff (mocked HTTP)
# --------------------------------------------------------------------------


SAMPLE_DIFF = (
    "diff --git a/app/foo.py b/app/foo.py\n"
    "index 1111111..2222222 100644\n"
    "--- a/app/foo.py\n"
    "+++ b/app/foo.py\n"
    "@@ -1,2 +1,3 @@\n"
    " def foo():\n"
    "-    return 1\n"
    "+    # bumped\n"
    "+    return 2\n"
)


def _client(handler) -> httpx.AsyncClient:
    return httpx.AsyncClient(
        transport=httpx.MockTransport(handler), follow_redirects=True
    )


def test_fetch_pr_diff_returns_body_for_200() -> None:
    captured: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["url"] = str(request.url)
        captured["accept"] = request.headers.get("Accept")
        captured["ua"] = request.headers.get("User-Agent")
        return httpx.Response(200, text=SAMPLE_DIFF)

    async def run() -> str:
        async with _client(handler) as client:
            return await fetch_pr_diff(
                "https://github.com/owner/repo/pull/42", client=client
            )

    body = asyncio.run(run())
    assert body == SAMPLE_DIFF
    assert captured["url"] == "https://github.com/owner/repo/pull/42.diff"
    assert "diff" in (captured["accept"] or "")
    # User-Agent must be set — GitHub rejects requests without one.
    assert captured["ua"]


def test_fetch_pr_diff_follows_redirect() -> None:
    """The .diff endpoint 302-redirects to a CDN URL; we must follow it."""

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith(".diff"):
            return httpx.Response(
                302,
                headers={
                    "Location": "https://cdn.example.invalid/blob/diff.txt"
                },
            )
        return httpx.Response(200, text=SAMPLE_DIFF)

    async def run() -> str:
        async with _client(handler) as client:
            return await fetch_pr_diff(
                "https://github.com/owner/repo/pull/42", client=client
            )

    assert asyncio.run(run()) == SAMPLE_DIFF


def test_fetch_pr_diff_404_raises_descriptive_error() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(404, text="Not Found")

    async def run() -> None:
        async with _client(handler) as client:
            await fetch_pr_diff(
                "https://github.com/owner/repo/pull/9999", client=client
            )

    with pytest.raises(GitHubParserError) as exc_info:
        asyncio.run(run())
    assert "404" in str(exc_info.value)
    assert "owner/repo#9999" in str(exc_info.value)


def test_fetch_pr_diff_403_rate_limit() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(403, text="rate limit exceeded")

    async def run() -> None:
        async with _client(handler) as client:
            await fetch_pr_diff(
                "https://github.com/o/r/pull/1", client=client
            )

    with pytest.raises(GitHubParserError) as exc_info:
        asyncio.run(run())
    assert "403" in str(exc_info.value)


def test_fetch_pr_diff_other_5xx_raises() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, text="boom")

    async def run() -> None:
        async with _client(handler) as client:
            await fetch_pr_diff(
                "https://github.com/o/r/pull/1", client=client
            )

    with pytest.raises(GitHubParserError) as exc_info:
        asyncio.run(run())
    assert "500" in str(exc_info.value)


def test_fetch_pr_diff_empty_body_raises() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text="   \n")

    async def run() -> None:
        async with _client(handler) as client:
            await fetch_pr_diff(
                "https://github.com/o/r/pull/1", client=client
            )

    with pytest.raises(GitHubParserError) as exc_info:
        asyncio.run(run())
    assert "empty" in str(exc_info.value).lower()


def test_fetch_pr_diff_network_error_wrapped() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("boom", request=request)

    async def run() -> None:
        async with _client(handler) as client:
            await fetch_pr_diff(
                "https://github.com/o/r/pull/1", client=client
            )

    with pytest.raises(GitHubParserError) as exc_info:
        asyncio.run(run())
    assert "network error" in str(exc_info.value).lower()


def test_fetch_pr_diff_invalid_url_raises_before_http() -> None:
    """A bad URL must fail without ever issuing an HTTP request."""
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        return httpx.Response(200, text=SAMPLE_DIFF)

    async def run() -> None:
        async with _client(handler) as client:
            await fetch_pr_diff(
                "https://gitlab.com/o/r/pull/1", client=client
            )

    with pytest.raises(GitHubParserError):
        asyncio.run(run())
    assert calls["n"] == 0
