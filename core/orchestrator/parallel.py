"""
Parallel orchestrator for v0.2.

Runs all agents concurrently with asyncio.gather(return_exceptions=True)
so a single agent failure does not block its peers. After each agent
finishes (success or failure), an optional progress callback is invoked
so the API/SSE layer can stream progress.
"""
from __future__ import annotations

import asyncio
import inspect
import logging
from typing import Awaitable, Callable, Optional, Union

from core.agents.base_agent import BaseAgent
from core.schemas import CodeChange, ReviewContext, ReviewResult

logger = logging.getLogger(__name__)

AgentOutcome = Union[ReviewResult, BaseException]
ProgressCallback = Callable[[str, AgentOutcome], Optional[Awaitable[None]]]


class ParallelOrchestrator:
    """并行编排器: 用 asyncio.gather 同时调度所有 Agent。

    设计要点:
    - asyncio.gather(return_exceptions=True): 单 Agent 失败不阻塞其他 Agent;
      失败的 Agent 在结果列表中以异常对象形式透传, 由调用方 (Aggregator)
      决定如何展示。
    - progress_callback: 每个 Agent 完成时回调一次, 收到 (agent_name, outcome),
      其中 outcome 为 ReviewResult 或异常实例。回调可同步或异步。
    - max_concurrency: 多 Agent 共享 LLM 客户端时, 用 Semaphore 限制总并发,
      防止触发 API 限流。None 表示不限制。
    """

    def __init__(
        self,
        agents: list[BaseAgent],
        progress_callback: Optional[ProgressCallback] = None,
        max_concurrency: Optional[int] = None,
    ) -> None:
        if not agents:
            raise ValueError("ParallelOrchestrator requires at least one agent")
        if max_concurrency is not None and max_concurrency < 1:
            raise ValueError(
                f"max_concurrency must be >= 1, got {max_concurrency}"
            )
        self.agents = agents
        self._progress_callback = progress_callback
        self._semaphore = (
            asyncio.Semaphore(max_concurrency)
            if max_concurrency is not None
            else None
        )

    async def run(
        self,
        changes: list[CodeChange],
        context: Optional[ReviewContext] = None,
    ) -> list[AgentOutcome]:
        """并行运行所有 Agent, 顺序与 self.agents 一致。

        失败的 Agent 在返回列表中以异常对象形式出现 (不会 raise)。

        v0.4: ``context`` 透传给每个 Agent 的 ``review(changes, context)`` 调用。
        ``context=None`` 时行为等价于 v0.2 (DoD: use_rag=False 行为不变)。
        """
        tasks = [self._run_one(agent, changes, context) for agent in self.agents]
        return await asyncio.gather(*tasks, return_exceptions=True)

    async def _run_one(
        self,
        agent: BaseAgent,
        changes: list[CodeChange],
        context: Optional[ReviewContext],
    ) -> ReviewResult:
        async def _do() -> ReviewResult:
            logger.info(f"Running agent: {agent.name}")
            try:
                result = await agent.review(changes, context)
            except Exception as exc:
                logger.warning(f"Agent {agent.name} failed: {exc!r}")
                await self._notify(agent.name, exc)
                raise
            logger.info(
                f"Agent {agent.name} found {len(result.issues)} issues "
                f"in {result.duration_ms}ms"
            )
            await self._notify(agent.name, result)
            return result

        if self._semaphore is None:
            return await _do()
        async with self._semaphore:
            return await _do()

    async def _notify(self, agent_name: str, outcome: AgentOutcome) -> None:
        if self._progress_callback is None:
            return
        ret = self._progress_callback(agent_name, outcome)
        if inspect.isawaitable(ret):
            await ret
