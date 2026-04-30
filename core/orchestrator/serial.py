"""
Serial orchestrator for v0.1.

Runs agents one by one and collects their results.
Parallel orchestration is deferred to v0.2.
"""
import logging
from core.agents.base_agent import BaseAgent
from core.schemas import CodeChange, ReviewResult

logger = logging.getLogger(__name__)


class SerialOrchestrator:
    """串行编排器:依次调用每个 Agent,收集结果。"""

    def __init__(self, agents: list[BaseAgent]):
        if not agents:
            raise ValueError("SerialOrchestrator requires at least one agent")
        self.agents = agents

    async def run(self, changes: list[CodeChange]) -> list[ReviewResult]:
        """
        对所有变更块,依次运行每个 Agent。

        v0.1 阶段:每个 Agent 都看到完整的 changes,
        不做任务切分,不做去重。

        Args:
            changes: DiffParser 解析后的所有代码变更。

        Returns:
            每个 Agent 的 ReviewResult,顺序与 self.agents 一致。
        """
        results: list[ReviewResult] = []
        for agent in self.agents:
            logger.info(f"Running agent: {agent.name}")
            result = await agent.review(changes)
            logger.info(
                f"Agent {agent.name} found {len(result.issues)} issues "
                f"in {result.duration_ms}ms"
            )
            results.append(result)
        return results