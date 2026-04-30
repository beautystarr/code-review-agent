"""
Unit tests for SecurityAgent.

Mirrors the structure of test_logic_agent.py: only covers what is unique
to this agent (name/focus/prompt wiring) and the canonical happy path.
"""
from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock, MagicMock

from tenacity import wait_none

from core.agents.prompts import load_prompt
from core.agents.security_agent import SecurityAgent
from core.schemas import CodeChange


def _make_change() -> CodeChange:
    return CodeChange(
        file="src/auth.py",
        start_line=20,
        end_line=22,
        content="query = f\"SELECT * FROM users WHERE id = {user_id}\"\n",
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


def _build_agent(client: MagicMock) -> SecurityAgent:
    agent = SecurityAgent(client=client)
    agent._call_llm.retry.wait = wait_none()
    return agent


def test_class_attributes() -> None:
    assert SecurityAgent.name == "security"
    assert "注入" in SecurityAgent.focus


def test_review_returns_parsed_issues() -> None:
    payload = (
        '{"issues": ['
        '{"severity": "critical", "file": "src/auth.py", "line": 20, '
        '"message": "潜在 SQL 注入：使用 f-string 拼接 SQL", '
        '"suggestion": "使用参数化查询"}'
        ']}'
    )
    client = _make_client(_make_message(payload))
    agent = _build_agent(client)

    result = asyncio.run(agent.review([_make_change()]))

    assert result.agent_name == "security"
    assert result.issue_count() == 1
    issue = result.issues[0]
    assert issue.severity == "critical"
    assert issue.file == "src/auth.py"
    assert "SQL" in issue.message


def test_review_passes_security_prompt_to_llm() -> None:
    """Verify the agent calls the LLM with the prompt loaded for its name."""
    client = _make_client(_make_message('{"issues": []}'))
    agent = _build_agent(client)

    asyncio.run(agent.review([_make_change()]))

    kwargs = client.messages.create.await_args.kwargs
    assert kwargs["system"] == load_prompt("security")


def test_review_with_empty_changes_skips_api_call() -> None:
    client = _make_client(_make_message('{"issues": []}'))
    agent = _build_agent(client)

    result = asyncio.run(agent.review([]))

    assert result.agent_name == "security"
    assert result.issues == []
    assert result.duration_ms == 0
    client.messages.create.assert_not_called()
