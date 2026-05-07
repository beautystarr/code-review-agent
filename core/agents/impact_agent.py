"""
ImpactAgent: review whether a code change breaks its callers / interfaces.

The other 5 v0.4 Agents reason mostly about the diff itself; this one
specifically inspects how the change interacts with surrounding code
(retrieved by the ContextEnricher) and looks for *blast-radius* issues:

- 函数签名变化 (参数增减 / 类型变化 / 默认值变化)
- 返回值结构变化
- 抛出新的异常但 caller 未捕获
- 接口/协议契约破坏 (interface 字段、方法约束)

When ``context`` is None or has no caller-class chunks, the Agent still
runs but should report little because it has no caller code to compare
against — it must NOT fabricate breakages.
"""
from __future__ import annotations

import time
from typing import Optional

from anthropic import APIError, AsyncAnthropic
from pydantic import BaseModel, ValidationError
from tenacity import (
    retry,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)

from core.agents.base_agent import BaseAgent
from core.agents.context_format import format_user_prompt
from core.agents.prompts import load_prompt
from core.schemas import CodeChange, ReviewContext, ReviewIssue, ReviewResult

DEFAULT_MODEL = "glm-4.5"
MAX_OUTPUT_TOKENS = 1024


class _LlmResponse(BaseModel):
    issues: list[ReviewIssue]


def _strip_code_fence(text: str) -> str:
    s = text.strip()
    if not s.startswith("```"):
        return s
    lines = s.splitlines()
    lines = lines[1:]
    if lines and lines[-1].startswith("```"):
        lines = lines[:-1]
    return "\n".join(lines).strip()


class ImpactAgent(BaseAgent):
    """Caller / interface-impact review agent (v0.4)."""

    name = "impact"
    focus = "调用链破坏: caller 兼容性、接口契约、未处理异常"

    def __init__(
        self,
        client: Optional[AsyncAnthropic] = None,
        model: str = DEFAULT_MODEL,
    ) -> None:
        self._client = client if client is not None else AsyncAnthropic()
        self._model = model

    async def review(
        self,
        changes: list[CodeChange],
        context: Optional[ReviewContext] = None,
    ) -> ReviewResult:
        start = time.perf_counter()
        if not changes:
            return ReviewResult(agent_name=self.name, issues=[], duration_ms=0)

        raw_text = await self._call_llm(format_user_prompt(changes, context))
        json_text = _strip_code_fence(raw_text)

        try:
            parsed = _LlmResponse.model_validate_json(json_text)
        except ValidationError as e:
            raise ValueError(
                f"ImpactAgent: LLM response failed schema validation: {e}"
            ) from e

        duration_ms = int((time.perf_counter() - start) * 1000)
        return ReviewResult(
            agent_name=self.name,
            issues=parsed.issues,
            duration_ms=duration_ms,
        )

    @retry(
        retry=retry_if_exception_type(APIError),
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=1, max=10),
        reraise=True,
    )
    async def _call_llm(self, user_prompt: str) -> str:
        response = await self._client.messages.create(
            model=self._model,
            max_tokens=MAX_OUTPUT_TOKENS,
            system=load_prompt(self.name),
            messages=[{"role": "user", "content": user_prompt}],
        )
        chunks: list[str] = []
        for block in response.content:
            text = getattr(block, "text", None)
            if text:
                chunks.append(text)
        return "".join(chunks)
