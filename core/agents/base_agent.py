"""
Abstract base class for all review agents.

All concrete agents (LogicAgent, SecurityAgent, ...) MUST inherit
from BaseAgent and implement the `review` method.
"""
from abc import ABC, abstractmethod

from core.schemas import CodeChange, ReviewResult


class BaseAgent(ABC):
    """
    所有 review agent 的抽象基类。

    子类必须:
    1. 设置类属性 `name`(用于日志、报告中标识)
    2. 设置类属性 `focus`(说明该 agent 关注什么)
    3. 实现 async 方法 `review`
    """

    name: str
    focus: str

    def __init_subclass__(cls, **kwargs):
        """子类被定义时自动校验必要属性是否设置。"""
        super().__init_subclass__(**kwargs)
        if not getattr(cls, "name", None):
            raise TypeError(f"{cls.__name__} must define class attribute `name`")
        if not getattr(cls, "focus", None):
            raise TypeError(f"{cls.__name__} must define class attribute `focus`")

    @abstractmethod
    async def review(self, changes: list[CodeChange]) -> ReviewResult:
        """
        对一批代码变更执行 review。

        Args:
            changes: DiffParser 解析出的所有变更块。

        Returns:
            包含所有发现的 ReviewResult。

        Raises:
            实现可抛出 API 调用失败、解析失败等异常,
            由 Orchestrator 决定如何处理。
        """
        ...