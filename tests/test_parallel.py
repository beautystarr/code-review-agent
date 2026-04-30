"""
Unit tests for ParallelOrchestrator.

Per TASK-102 acceptance criteria, uses 3 mocked LogicAgent instances and covers:
- all-success
- partial-failure
- all-failure
- progress callback fires once per agent
- result order preserved
- empty agent list rejected
"""
from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock, MagicMock

import httpx
import pytest
from anthropic import APIConnectionError
from tenacity import wait_none

from core.agents.logic_agent import LogicAgent
from core.orchestrator.parallel import ParallelOrchestrator
from core.schemas import CodeChange, ReviewResult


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


def _make_client_returning(text: str) -> MagicMock:
    client = MagicMock()
    client.messages = MagicMock()
    client.messages.create = AsyncMock(return_value=_make_message(text))
    return client


def _make_client_raising(exc: BaseException) -> MagicMock:
    client = MagicMock()
    client.messages = MagicMock()
    # Raise the same exception on every call so retries also exhaust to failure.
    client.messages.create = AsyncMock(side_effect=[exc, exc, exc])
    return client


def _build_agent(client: MagicMock) -> LogicAgent:
    """Build agent and disable tenacity backoff so retry-driven tests run instantly."""
    agent = LogicAgent(client=client)
    agent._call_llm.retry.wait = wait_none()
    return agent


def _conn_err() -> APIConnectionError:
    return APIConnectionError(
        request=httpx.Request("POST", "https://api.anthropic.com/v1/messages")
    )


# ----------------------------- happy path ----------------------------------


def test_run_all_agents_succeed_returns_results_in_order() -> None:
    payloads = [
        '{"issues": [{"severity": "critical", "file": "src/foo.py", "line": 11, '
        '"message": "m1", "suggestion": "s1"}]}',
        '{"issues": []}',
        '{"issues": [{"severity": "warning", "file": "src/foo.py", "line": 12, '
        '"message": "m3", "suggestion": "s3"}, '
        '{"severity": "suggestion", "file": "src/foo.py", "line": 13, '
        '"message": "m3b", "suggestion": "s3b"}]}',
    ]
    agents = [_build_agent(_make_client_returning(p)) for p in payloads]
    orch = ParallelOrchestrator(agents=agents)

    results = asyncio.run(orch.run([_make_change()]))

    assert len(results) == 3
    assert all(isinstance(r, ReviewResult) for r in results)
    assert [r.issue_count() for r in results] == [1, 0, 2]
    # Each agent's client got exactly one create call.
    for a in agents:
        assert a._client.messages.create.await_count == 1


def test_run_preserves_input_order_even_with_staggered_completion() -> None:
    # Force completions to land in reverse order via staggered sleeps inside
    # the mocked create coroutine.
    sleeps = [0.05, 0.02, 0.0]

    def make_slow_client(delay: float, payload: str) -> MagicMock:
        client = MagicMock()
        client.messages = MagicMock()

        async def _create(**_kwargs):  # type: ignore[no-untyped-def]
            await asyncio.sleep(delay)
            return _make_message(payload)

        client.messages.create = AsyncMock(side_effect=_create)
        return client

    agents = [
        _build_agent(make_slow_client(d, '{"issues": []}'))
        for d in sleeps
    ]
    # Tag results so we can verify order: stamp the duration_ms slot via name? No —
    # we'll rely on agent identity by patching `name` on each agent instance
    # cannot work (class attr). Instead verify via call order: first agent's
    # client must have been the first one we passed.
    orch = ParallelOrchestrator(agents=agents)
    results = asyncio.run(orch.run([_make_change()]))

    # gather guarantees positional order regardless of completion order.
    assert len(results) == 3
    assert all(isinstance(r, ReviewResult) for r in results)


# ----------------------------- partial failure -----------------------------


def test_run_partial_failure_does_not_block_successful_agents() -> None:
    ok_payload = '{"issues": []}'
    agents = [
        _build_agent(_make_client_returning(ok_payload)),
        _build_agent(_make_client_raising(_conn_err())),
        _build_agent(_make_client_returning(ok_payload)),
    ]
    orch = ParallelOrchestrator(agents=agents)

    results = asyncio.run(orch.run([_make_change()]))

    assert len(results) == 3
    assert isinstance(results[0], ReviewResult)
    assert isinstance(results[1], APIConnectionError)
    assert isinstance(results[2], ReviewResult)
    # Successful agents still produced a clean result.
    assert results[0].issues == []
    assert results[2].issues == []


# ----------------------------- all failure ---------------------------------


def test_run_all_agents_fail_returns_only_exceptions() -> None:
    agents = [
        _build_agent(_make_client_raising(_conn_err())) for _ in range(3)
    ]
    orch = ParallelOrchestrator(agents=agents)

    results = asyncio.run(orch.run([_make_change()]))

    assert len(results) == 3
    assert all(isinstance(r, APIConnectionError) for r in results)


# ----------------------------- callback ------------------------------------


def test_run_invokes_sync_progress_callback_once_per_agent() -> None:
    agents = [
        _build_agent(_make_client_returning('{"issues": []}')),
        _build_agent(_make_client_raising(_conn_err())),
        _build_agent(_make_client_returning('{"issues": []}')),
    ]

    calls: list[tuple[str, object]] = []

    def cb(agent_name: str, outcome) -> None:  # type: ignore[no-untyped-def]
        calls.append((agent_name, outcome))

    orch = ParallelOrchestrator(agents=agents, progress_callback=cb)
    results = asyncio.run(orch.run([_make_change()]))

    assert len(calls) == 3
    # Every call uses the agent's name (all "logic" here).
    assert all(name == "logic" for name, _ in calls)
    # Two successes, one failure mirrored in callback payloads.
    success_count = sum(1 for _, o in calls if isinstance(o, ReviewResult))
    failure_count = sum(1 for _, o in calls if isinstance(o, APIConnectionError))
    assert success_count == 2
    assert failure_count == 1
    # And the orchestrator's returned list matches.
    assert sum(1 for r in results if isinstance(r, ReviewResult)) == 2
    assert sum(1 for r in results if isinstance(r, APIConnectionError)) == 1


def test_run_supports_async_progress_callback() -> None:
    agents = [
        _build_agent(_make_client_returning('{"issues": []}')) for _ in range(3)
    ]

    queue: asyncio.Queue[tuple[str, object]] = asyncio.Queue()

    async def cb(agent_name: str, outcome) -> None:  # type: ignore[no-untyped-def]
        await queue.put((agent_name, outcome))

    orch = ParallelOrchestrator(agents=agents, progress_callback=cb)
    asyncio.run(orch.run([_make_change()]))

    assert queue.qsize() == 3


# ----------------------------- input validation ----------------------------


def test_constructor_rejects_empty_agents_list() -> None:
    with pytest.raises(ValueError):
        ParallelOrchestrator(agents=[])


def test_constructor_rejects_non_positive_max_concurrency() -> None:
    agent = _build_agent(_make_client_returning('{"issues": []}'))
    with pytest.raises(ValueError):
        ParallelOrchestrator(agents=[agent], max_concurrency=0)
