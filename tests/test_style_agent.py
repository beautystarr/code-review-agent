"""
Unit tests for StyleAgent. See test_security_agent.py for shared rationale.
"""
from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock, MagicMock

from tenacity import wait_none

from core.agents.prompts import load_prompt
from core.agents.style_agent import StyleAgent
from core.schemas import CodeChange


def _make_change() -> CodeChange:
    return CodeChange(
        file="src/utils.py",
        start_line=1,
        end_line=3,
        content="def DoStuff(X):\n    return X+1\n",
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


def _build_agent(client: MagicMock) -> StyleAgent:
    agent = StyleAgent(client=client)
    agent._call_llm.retry.wait = wait_none()
    return agent


def test_class_attributes() -> None:
    assert StyleAgent.name == "style"
    assert "命名" in StyleAgent.focus


def test_review_returns_parsed_issues() -> None:
    payload = (
        '{"issues": ['
        '{"severity": "suggestion", "file": "src/utils.py", "line": 1, '
        '"message": "函数名应使用 snake_case", '
        '"suggestion": "重命名为 do_stuff"}'
        ']}'
    )
    client = _make_client(_make_message(payload))
    agent = _build_agent(client)

    result = asyncio.run(agent.review([_make_change()]))

    assert result.agent_name == "style"
    assert result.issue_count() == 1
    assert result.issues[0].severity == "suggestion"


def test_review_passes_style_prompt_to_llm() -> None:
    client = _make_client(_make_message('{"issues": []}'))
    agent = _build_agent(client)

    asyncio.run(agent.review([_make_change()]))

    kwargs = client.messages.create.await_args.kwargs
    assert kwargs["system"] == load_prompt("style")


def test_review_with_empty_changes_skips_api_call() -> None:
    client = _make_client(_make_message('{"issues": []}'))
    agent = _build_agent(client)

    result = asyncio.run(agent.review([]))

    assert result.agent_name == "style"
    assert result.issues == []
    assert result.duration_ms == 0
    client.messages.create.assert_not_called()
