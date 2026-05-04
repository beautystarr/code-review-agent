"""
GitHub PR URL → unified diff text.

Per CLAUDE.md (v0.3 boundaries):
- GitHubParser 只负责 PR URL → diff 文本, 不修改 diff 内容.
- 不做 OAuth — 仅支持公开 PR.
- 不调用 LLM, 不修改用户仓库.

The fetched text is handed verbatim to ``core.parser.diff_parser.parse_diff_text``;
no normalization happens here.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Optional

import httpx

# Accepts the standard PR URL plus any GitHub web subpage suffix (e.g.
# /files, /commits) and arbitrary query strings — those are discarded.
_PR_URL_RE = re.compile(
    r"^https?://(?:www\.)?github\.com/"
    r"(?P<owner>[A-Za-z0-9_.\-]+)/"
    r"(?P<repo>[A-Za-z0-9_.\-]+)/"
    r"pull/(?P<number>\d+)"
    r"(?:[/?#].*)?$"
)

_DEFAULT_USER_AGENT = "code-review-mas/0.3"


class GitHubParserError(ValueError):
    """Raised when a GitHub PR URL cannot be parsed or fetched."""


@dataclass(frozen=True)
class PRRef:
    """Identifies a single GitHub pull request."""

    owner: str
    repo: str
    number: int

    @property
    def diff_url(self) -> str:
        # The public ``.diff`` endpoint returns the unified diff for any
        # public PR without authentication. It 302-redirects to a signed
        # CDN URL, so callers must follow redirects.
        return (
            f"https://github.com/{self.owner}/{self.repo}"
            f"/pull/{self.number}.diff"
        )


def parse_pr_url(url: str) -> PRRef:
    """Parse a GitHub PR URL into a :class:`PRRef`.

    Args:
        url: A GitHub PR URL such as
            ``https://github.com/owner/repo/pull/123`` or
            ``https://github.com/owner/repo/pull/123/files``.

    Returns:
        The parsed reference.

    Raises:
        GitHubParserError: when the input is not a recognisable GitHub
            PR URL (issues, releases, plain repo URLs, non-github hosts).
    """
    if not isinstance(url, str) or not url.strip():
        raise GitHubParserError("PR URL must be a non-empty string")

    match = _PR_URL_RE.match(url.strip())
    if match is None:
        raise GitHubParserError(f"not a valid GitHub PR URL: {url!r}")

    return PRRef(
        owner=match.group("owner"),
        repo=match.group("repo"),
        number=int(match.group("number")),
    )


async def fetch_pr_diff(
    url: str,
    *,
    client: Optional[httpx.AsyncClient] = None,
    timeout: float = 30.0,
) -> str:
    """Fetch the unified diff text for a public GitHub PR.

    Args:
        url: GitHub PR URL.
        client: Optional pre-built async client (used by tests for
            mocking). When ``None``, a one-shot client is built and
            closed for this call.
        timeout: Per-request timeout in seconds. Ignored when ``client``
            is supplied — the caller's configuration wins.

    Returns:
        Unified diff text suitable for
        :func:`core.parser.diff_parser.parse_diff_text`.

    Raises:
        GitHubParserError: invalid URL, network error, non-2xx response,
            empty body, or the PR could not be located.
    """
    ref = parse_pr_url(url)
    headers = {
        "Accept": "application/vnd.github.diff, text/plain;q=0.9, */*;q=0.1",
        "User-Agent": _DEFAULT_USER_AGENT,
    }

    own_client = client is None
    http = client or httpx.AsyncClient(
        timeout=timeout, follow_redirects=True
    )
    try:
        try:
            resp = await http.get(ref.diff_url, headers=headers)
        except httpx.HTTPError as exc:
            raise GitHubParserError(
                f"network error fetching {ref.diff_url}: {exc}"
            ) from exc

        if resp.status_code == 404:
            raise GitHubParserError(
                f"PR not found (404): {ref.owner}/{ref.repo}#{ref.number}"
            )
        if resp.status_code == 403:
            raise GitHubParserError(
                "GitHub rejected request (403, possibly rate-limited): "
                f"{ref.owner}/{ref.repo}#{ref.number}"
            )
        if resp.status_code >= 400:
            raise GitHubParserError(
                f"GitHub returned HTTP {resp.status_code} for "
                f"{ref.owner}/{ref.repo}#{ref.number}"
            )

        body = resp.text
        if not body.strip():
            raise GitHubParserError(
                f"GitHub returned an empty diff for "
                f"{ref.owner}/{ref.repo}#{ref.number}"
            )
        return body
    finally:
        if own_client:
            await http.aclose()
