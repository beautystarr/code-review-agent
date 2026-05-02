"""
Unit tests for TestAgent. See test_security_agent.py for shared rationale.
"""
from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock, MagicMock

from tenacity import wait_none

from core.agents.prompts import load_prompt
from core.agents.test_agent import TestAgent
from core.schemas import CodeChange


def _make_change() -> CodeChange:
    return CodeChange(
        file="tests/test_login.py",
        start_line=10,
        end_line=14,
        content="def test_login_ok():\n    assert login('a','b') is not None\n",
    )


def _make_message(text: str) -> MagicMock:
    block = MagicMock()
    block.text = text
    msg = MagicMock()
    msg.content = [block]
    return msg


def _make_client(create_return) -> MagicMock:
    client = MagicMock()
    client.messages = MagicMock()
    client.messages.create = AsyncMock(return_value=create_return)
    return client


def _build_agent(client: MagicMock) -> TestAgent:
    agent = TestAgent(client=client)
    agent._call_llm.retry.wait = wait_none()
    return agent


def test_class_attributes() -> None:
    assert TestAgent.name == "test"
    assert "测试覆盖" in TestAgent.focus


def test_review_returns_parsed_issues() -> None:
    payload = (
        '{"issues": ['
        '{"severity": "warning", "file": "tests/test_login.py", "line": 11, '
        '"message": "断言过弱：未校验返回值结构", '
        '"suggestion": "增加对返回字段的具体断言"}'
        ']}'
    )
    client = _make_client(_make_message(payload))
    agent = _build_agent(client)

    result = asyncio.run(agent.review([_make_change()]))

    assert result.agent_name == "test"
    assert result.issue_count() == 1
    assert "断言" in result.issues[0].message


def test_review_passes_test_prompt_to_llm() -> None:
    client = _make_client(_make_message('{"issues": []}'))
    agent = _build_agent(client)

    asyncio.run(agent.review([_make_change()]))

    kwargs = client.messages.create.await_args.kwargs
    assert kwargs["system"] == load_prompt("test")


def test_review_with_empty_changes_skips_api_call() -> None:
    client = _make_client(_make_message('{"issues": []}'))
    agent = _build_agent(client)

    result = asyncio.run(agent.review([]))

    assert result.agent_name == "test"
    assert result.issues == []
    assert result.duration_ms == 0
    client.messages.create.assert_not_called()
