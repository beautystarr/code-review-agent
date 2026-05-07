"""
Unit tests for ImpactAgent (v0.4).

Mirrors the existing per-agent test files: name/focus/prompt-wiring
plus a context-injection happy path that asserts the Retrieved Context
and Commit Message sections actually reach the LLM call.
"""
from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock, MagicMock

from tenacity import wait_none

from core.agents.impact_agent import ImpactAgent
from core.agents.prompts import load_prompt
from core.schemas import CodeChange, CodeChunkContext, ReviewContext


def _make_change() -> CodeChange:
    return CodeChange(
        file="src/billing/payment.py",
        start_line=10,
        end_line=14,
        content=(
            "def process_payment(amount, account, currency):\n"
            "    if currency != 'USD':\n"
            "        raise ValueError('only USD')\n"
            "    return charge_account(account, amount)\n"
        ),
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


def _build_agent(client: MagicMock) -> ImpactAgent:
    agent = ImpactAgent(client=client)
    agent._call_llm.retry.wait = wait_none()
    return agent


def test_class_attributes() -> None:
    assert ImpactAgent.name == "impact"
    assert "调用链" in ImpactAgent.focus


def test_review_returns_parsed_issues() -> None:
    payload = (
        '{"issues": ['
        '{"severity": "critical", "file": "src/billing/payment.py", "line": 10, '
        '"message": "新增 currency 参数, caller src/api/checkout.py:80 未传递", '
        '"suggestion": "为 caller 提供默认值或更新调用方"}'
        ']}'
    )
    client = _make_client(_make_message(payload))
    agent = _build_agent(client)

    result = asyncio.run(agent.review([_make_change()]))

    assert result.agent_name == "impact"
    assert result.issue_count() == 1
    issue = result.issues[0]
    assert issue.severity == "critical"
    assert "currency" in issue.message


def test_review_uses_impact_prompt() -> None:
    client = _make_client(_make_message('{"issues": []}'))
    agent = _build_agent(client)

    asyncio.run(agent.review([_make_change()]))

    kwargs = client.messages.create.await_args.kwargs
    assert kwargs["system"] == load_prompt("impact")


def test_review_injects_retrieved_context_and_commit_message() -> None:
    client = _make_client(_make_message('{"issues": []}'))
    agent = _build_agent(client)

    ctx = ReviewContext(
        changes=[_make_change()],
        retrieved_chunks=[
            CodeChunkContext(
                file="src/api/checkout.py",
                content="def checkout():\n    return process_payment(10, acct)\n",
                chunk_type="function",
                relevance_score=0.9,
                context_type="caller",
            ),
        ],
        commit_message="feat(billing): require explicit currency",
    )
    asyncio.run(agent.review([_make_change()], ctx))

    user_content = client.messages.create.await_args.kwargs["messages"][0]["content"]
    assert "Retrieved Context" in user_content
    assert "checkout.py" in user_content
    assert "Commit Message" in user_content
    assert "require explicit currency" in user_content
    # And the diff itself is still present.
    assert "process_payment" in user_content


def test_review_without_context_falls_back_to_v02_format() -> None:
    """use_rag=False / context=None → no extra sections in the user prompt."""
    client = _make_client(_make_message('{"issues": []}'))
    agent = _build_agent(client)

    asyncio.run(agent.review([_make_change()]))

    user_content = client.messages.create.await_args.kwargs["messages"][0]["content"]
    assert "Retrieved Context" not in user_content
    assert "Commit Message" not in user_content
    assert "Diff Changes" in user_content


def test_review_with_empty_changes_skips_api_call() -> None:
    client = _make_client(_make_message('{"issues": []}'))
    agent = _build_agent(client)

    result = asyncio.run(agent.review([]))

    assert result.agent_name == "impact"
    assert result.issues == []
    assert result.duration_ms == 0
    client.messages.create.assert_not_called()
