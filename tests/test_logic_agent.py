"""
Unit tests for LogicAgent.

Covers:
1. Normal return: LLM returns valid JSON → ReviewResult with issues.
2. API failure retry: APIError twice then success → 3 calls total.
3. JSON validation failure: malformed text → ValueError raised.
4. Empty changes → no API call, empty ReviewResult.
"""
from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock, MagicMock

import httpx
import pytest
from anthropic import APIConnectionError
from tenacity import wait_none

from core.agents.logic_agent import LogicAgent
from core.schemas import CodeChange


def _make_change() -> CodeChange:
    return CodeChange(
        file="src/foo.py",
        start_line=10,
        end_line=12,
        content="def foo(x):\n    return x.value\n",
    )


def _make_message(text: str) -> MagicMock:
    block = MagicMock()
    block.text = text
    msg = MagicMock()
    msg.content = [block]
    return msg


def _make_client(create_side_effect=None, create_return=None) -> MagicMock:
    client = MagicMock()
    client.messages = MagicMock()
    if create_side_effect is not None:
        client.messages.create = AsyncMock(side_effect=create_side_effect)
    else:
        client.messages.create = AsyncMock(return_value=create_return)
    return client


def _build_agent(client: MagicMock) -> LogicAgent:
    """Build agent and disable tenacity backoff so retry tests run instantly."""
    agent = LogicAgent(client=client)
    # Replace exponential wait with no-op for test speed; retry count unchanged.
    agent._call_llm.retry.wait = wait_none()
    return agent


def test_review_returns_parsed_issues() -> None:
    payload = (
        '{"issues": ['
        '{"severity": "critical", "file": "src/foo.py", "line": 11, '
        '"message": "可能的空指针解引用", "suggestion": "在访问前判空"}'
        ']}'
    )
    client = _make_client(create_return=_make_message(payload))
    agent = _build_agent(client)

    result = asyncio.run(agent.review([_make_change()]))

    assert result.agent_name == "logic"
    assert result.issue_count() == 1
    issue = result.issues[0]
    assert issue.severity == "critical"
    assert issue.file == "src/foo.py"
    assert issue.line == 11
    assert "空指针" in issue.message
    assert client.messages.create.await_count == 1


def test_review_retries_on_api_error_then_succeeds() -> None:
    err = APIConnectionError(request=httpx.Request("POST", "https://api.anthropic.com/v1/messages"))
    success = _make_message('{"issues": []}')
    client = _make_client(create_side_effect=[err, err, success])
    agent = _build_agent(client)

    result = asyncio.run(agent.review([_make_change()]))

    assert client.messages.create.await_count == 3
    assert result.issues == []
    assert result.agent_name == "logic"


def test_review_reraises_after_exhausting_retries() -> None:
    err = APIConnectionError(request=httpx.Request("POST", "https://api.anthropic.com/v1/messages"))
    client = _make_client(create_side_effect=[err, err, err])
    agent = _build_agent(client)

    with pytest.raises(APIConnectionError):
        asyncio.run(agent.review([_make_change()]))

    assert client.messages.create.await_count == 3


def test_review_raises_value_error_on_invalid_json() -> None:
    client = _make_client(create_return=_make_message("this is not json"))
    agent = _build_agent(client)

    with pytest.raises(ValueError):
        asyncio.run(agent.review([_make_change()]))


def test_review_raises_value_error_on_schema_mismatch() -> None:
    # Valid JSON but wrong schema — missing required fields on issue.
    bad = '{"issues": [{"severity": "critical", "file": "src/foo.py"}]}'
    client = _make_client(create_return=_make_message(bad))
    agent = _build_agent(client)

    with pytest.raises(ValueError):
        asyncio.run(agent.review([_make_change()]))


def test_review_handles_markdown_fenced_json() -> None:
    fenced = '```json\n{"issues": []}\n```'
    client = _make_client(create_return=_make_message(fenced))
    agent = _build_agent(client)

    result = asyncio.run(agent.review([_make_change()]))
    assert result.issues == []


def test_review_with_empty_changes_skips_api_call() -> None:
    client = _make_client(create_return=_make_message('{"issues": []}'))
    agent = _build_agent(client)

    result = asyncio.run(agent.review([]))

    assert result.agent_name == "logic"
    assert result.issues == []
    assert result.duration_ms == 0
    client.messages.create.assert_not_called()


def test_class_attributes() -> None:
    assert LogicAgent.name == "logic"
    assert "业务逻辑" in LogicAgent.focus
