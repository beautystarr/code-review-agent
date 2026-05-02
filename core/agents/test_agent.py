"""
TestAgent: review code changes for testing concerns.

Focus areas: 测试覆盖、断言质量、边界场景、测试可维护性。
Same structural shape as LogicAgent; only `name`, `focus` and the
prompt loaded by name differ.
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
from core.agents.prompts import load_prompt
from core.schemas import CodeChange, ReviewIssue, ReviewResult

DEFAULT_MODEL = "glm-4.5"
MAX_OUTPUT_TOKENS = 1024


class _LlmResponse(BaseModel):
    issues: list[ReviewIssue]


def _format_changes(changes: list[CodeChange]) -> str:
    blocks: list[str] = []
    for c in changes:
        blocks.append(
            f"### {c.file} (lines {c.start_line}-{c.end_line})\n"
            f"```\n{c.content}\n```"
        )
    return "\n\n".join(blocks)


def _strip_code_fence(text: str) -> str:
    s = text.strip()
    if not s.startswith("```"):
        return s
    lines = s.splitlines()
    lines = lines[1:]
    if lines and lines[-1].startswith("```"):
        lines = lines[:-1]
    return "\n".join(lines).strip()


class TestAgent(BaseAgent):
    """Testing-focused review agent."""

    # Tell pytest not to collect this class — its name starts with "Test"
    # but it is application code, not a test suite.
    __test__ = False

    name = "test"
    focus = "测试覆盖、断言质量、边界场景、测试可维护性"

    def __init__(
        self,
        client: Optional[AsyncAnthropic] = None,
        model: str = DEFAULT_MODEL,
    ) -> None:
        self._client = client if client is not None else AsyncAnthropic()
        self._model = model

    async def review(self, changes: list[CodeChange]) -> ReviewResult:
        start = time.perf_counter()
        if not changes:
            return ReviewResult(agent_name=self.name, issues=[], duration_ms=0)

        raw_text = await self._call_llm(_format_changes(changes))
        json_text = _strip_code_fence(raw_text)

        try:
            parsed = _LlmResponse.model_validate_json(json_text)
        except ValidationError as e:
            raise ValueError(
                f"TestAgent: LLM response failed schema validation: {e}"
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
