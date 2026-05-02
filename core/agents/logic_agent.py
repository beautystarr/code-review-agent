"""
LogicAgent: review code changes for business-logic level issues.

Focus areas: 业务逻辑、空指针、边界条件、异常处理。
Calls the Anthropic Messages API and parses the response into ReviewResult.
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
    """LLM 返回内容的强类型契约，保证不绕过 Pydantic 校验。"""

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
    """Remove ```json ... ``` fences if the model wrapped the JSON in markdown."""
    s = text.strip()
    if not s.startswith("```"):
        return s
    lines = s.splitlines()
    lines = lines[1:]
    if lines and lines[-1].startswith("```"):
        lines = lines[:-1]
    return "\n".join(lines).strip()


class LogicAgent(BaseAgent):
    """
    Logic-focused review agent.

    Construction:
        client: optional AsyncAnthropic. Tests inject a mock; production passes
            None and the SDK reads ANTHROPIC_API_KEY from environment.
    """

    name = "logic"
    focus = "业务逻辑、空指针、边界条件、异常处理"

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
                f"LogicAgent: LLM response failed schema validation: {e}"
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
