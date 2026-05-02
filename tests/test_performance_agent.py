"""
Unit tests for PerformanceAgent. See test_security_agent.py for the
shared rationale on why these only cover the agent-specific surface.
"""
from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock, MagicMock

from tenacity import wait_none

from core.agents.performance_agent import PerformanceAgent
from core.agents.prompts import load_prompt
from core.schemas import CodeChange


def _make_change() -> CodeChange:
    return CodeChange(
        file="src/loader.py",
        start_line=5,
        end_line=8,
        content="for u in users:\n    db.query(f'select * from orders where uid={u.id}')\n",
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


def _build_agent(client: MagicMock) -> PerformanceAgent:
    agent = PerformanceAgent(client=client)
    agent._call_llm.retry.wait = wait_none()
    return agent


def test_class_attributes() -> None:
    assert PerformanceAgent.name == "performance"
    assert "复杂度" in PerformanceAgent.focus


def test_review_returns_parsed_issues() -> None:
    payload = (
        '{"issues": ['
        '{"severity": "warning", "file": "src/loader.py", "line": 6, '
        '"message": "N+1 查询", "suggestion": "改为批量 IN 查询"}'
        ']}'
    )
    client = _make_client(_make_message(payload))
    agent = _build_agent(client)

    result = asyncio.run(agent.review([_make_change()]))

    assert result.agent_name == "performance"
    assert result.issue_count() == 1
    assert "N+1" in result.issues[0].message


def test_review_passes_performance_prompt_to_llm() -> None:
    client = _make_client(_make_message('{"issues": []}'))
    agent = _build_agent(client)

    asyncio.run(agent.review([_make_change()]))

    kwargs = client.messages.create.await_args.kwargs
    assert kwargs["system"] == load_prompt("performance")


def test_review_with_empty_changes_skips_api_call() -> None:
    client = _make_client(_make_message('{"issues": []}'))
    agent = _build_agent(client)

    result = asyncio.run(agent.review([]))

    assert result.agent_name == "performance"
    assert result.issues == []
    assert result.duration_ms == 0
    client.messages.create.assert_not_called()
