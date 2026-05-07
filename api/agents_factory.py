"""
Map agent name -> instantiated BaseAgent.

Lives in the API layer (not core) because routing user-supplied agent
names to concrete classes is a protocol concern, not a domain one.
Tests inject a fake factory via ``app.dependency_overrides`` so they
never need a real Anthropic key.
"""
from __future__ import annotations

from typing import Callable

from core.agents.base_agent import BaseAgent
from core.agents.impact_agent import ImpactAgent
from core.agents.logic_agent import LogicAgent
from core.agents.performance_agent import PerformanceAgent
from core.agents.security_agent import SecurityAgent
from core.agents.style_agent import StyleAgent
from core.agents.test_agent import TestAgent

_REGISTRY: dict[str, type[BaseAgent]] = {
    "logic": LogicAgent,
    "security": SecurityAgent,
    "performance": PerformanceAgent,
    "style": StyleAgent,
    "test": TestAgent,
    "impact": ImpactAgent,
}


def build_agents(names: list[str]) -> list[BaseAgent]:
    """Instantiate the requested agents.

    Raises ValueError if a name is unknown — the route translates this
    into HTTP 400.
    """
    unknown = [n for n in names if n not in _REGISTRY]
    if unknown:
        raise ValueError(f"unknown agent name(s): {unknown}")
    return [_REGISTRY[n]() for n in names]


AgentFactory = Callable[[list[str]], list[BaseAgent]]


def get_agent_factory() -> AgentFactory:
    """FastAPI dependency hook for test injection."""
    return build_agents
