"""
Smoke + behaviour tests for the v0.2 FastAPI surface.

We swap the real Anthropic-backed agent factory for a FakeAgent so
tests stay hermetic — no API keys, no network. SSE streams are read
through FastAPI's TestClient with ``stream=True``.
"""
from __future__ import annotations

import asyncio
import json
from typing import Iterator, Optional

import httpx
import pytest
from fastapi.testclient import TestClient

from api.agents_factory import get_agent_factory
from api.main import app
from api.store import get_store
from core.agents.base_agent import BaseAgent
from core.schemas import CodeChange, ReviewContext, ReviewIssue, ReviewResult

SAMPLE_DIFF = """\
diff --git a/app/calc.py b/app/calc.py
index 1111111..2222222 100644
--- a/app/calc.py
+++ b/app/calc.py
@@ -1,2 +1,4 @@
 def add(a, b):
     return a + b
+def divide(a, b):
+    return a / b
"""


# ----------------------------- Fake agent ----------------------------------


class FakeAgent(BaseAgent):
    """Configurable stand-in for the real LLM-backed agents."""

    # Class-level placeholders satisfy BaseAgent.__init_subclass__;
    # we override them per-instance below.
    name = "fake"
    focus = "fake"

    def __init__(
        self,
        name: str,
        issues: Optional[list[ReviewIssue]] = None,
        raise_exc: Optional[BaseException] = None,
        delay: float = 0.0,
    ) -> None:
        # Instance-level shadowing of the class attr lets each
        # constructed agent report its own name through orchestrator
        # logging and progress callbacks.
        self.name = name
        self._issues = issues or []
        self._raise = raise_exc
        self._delay = delay

    async def review(
        self,
        changes: list[CodeChange],
        context: Optional[ReviewContext] = None,
    ) -> ReviewResult:
        if self._delay:
            await asyncio.sleep(self._delay)
        if self._raise is not None:
            raise self._raise
        return ReviewResult(
            agent_name=self.name, issues=self._issues, duration_ms=1
        )


def _basic_factory(names: list[str]) -> list[BaseAgent]:
    """All requested agents succeed, return zero issues."""
    return [FakeAgent(name=n) for n in names]


def _factory_with(plan: dict[str, FakeAgent]):
    def factory(names: list[str]) -> list[BaseAgent]:
        return [plan[n] for n in names]

    return factory


# ----------------------------- Fixtures ------------------------------------


@pytest.fixture(autouse=True)
def _reset_store_and_overrides() -> Iterator[None]:
    get_store().clear()
    app.dependency_overrides.clear()
    yield
    app.dependency_overrides.clear()
    get_store().clear()


@pytest.fixture
def client() -> Iterator[TestClient]:
    with TestClient(app) as c:
        yield c


# ----------------------------- Helpers -------------------------------------


def _post_review(
    client: TestClient,
    diff: str = SAMPLE_DIFF,
    agents: Optional[list[str]] = None,
) -> str:
    body: dict[str, object] = {"diff": diff}
    if agents is not None:
        body["agents"] = agents
    resp = client.post("/review", json=body)
    assert resp.status_code == 200, resp.text
    task_id = resp.json()["task_id"]
    assert isinstance(task_id, str) and task_id
    return task_id


def _read_sse(client: TestClient, task_id: str) -> list[dict[str, object]]:
    """Drain the SSE stream for a finished task into structured events.

    Each list entry is ``{"event": <name>, "data": <parsed json>}``.
    """
    events: list[dict[str, object]] = []
    with client.stream("GET", f"/stream/{task_id}") as resp:
        assert resp.status_code == 200
        current_event: Optional[str] = None
        current_data: list[str] = []
        for line in resp.iter_lines():
            if line == "":
                # Dispatch on blank-line separator.
                if current_event is not None and current_data:
                    payload = "\n".join(current_data)
                    events.append(
                        {"event": current_event, "data": json.loads(payload)}
                    )
                    if current_event == "complete":
                        return events
                current_event = None
                current_data = []
                continue
            if line.startswith(":"):  # comment / keepalive
                continue
            if line.startswith("event:"):
                current_event = line.split(":", 1)[1].strip()
            elif line.startswith("data:"):
                current_data.append(line.split(":", 1)[1].lstrip())
    return events


# ----------------------------- Health --------------------------------------


def test_healthz_returns_ok(client: TestClient) -> None:
    resp = client.get("/healthz")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok"}


# ----------------------------- POST /review --------------------------------


def test_create_review_returns_task_id(client: TestClient) -> None:
    app.dependency_overrides[get_agent_factory] = lambda: _basic_factory
    task_id = _post_review(client, agents=["logic"])
    # Returned id should be a real registered task.
    assert get_store().get(task_id) is not None


def test_create_review_unknown_agent_returns_400(client: TestClient) -> None:
    app.dependency_overrides[get_agent_factory] = lambda: _basic_factory
    resp = client.post(
        "/review", json={"diff": SAMPLE_DIFF, "agents": ["nope"]}
    )
    # Pydantic Literal rejects unknown names at validation time → 422.
    # Validation errors are still a "bad request"; either 422 or 400 is
    # acceptable, but it must not be 200.
    assert resp.status_code in (400, 422)


def test_create_review_empty_diff_rejected(client: TestClient) -> None:
    resp = client.post("/review", json={"diff": ""})
    assert resp.status_code == 422  # Pydantic min_length=1


def test_create_review_diff_with_no_changes_returns_400(
    client: TestClient,
) -> None:
    app.dependency_overrides[get_agent_factory] = lambda: _basic_factory
    # Pure-deletion diff → parser returns [] → 400.
    only_deletion = (
        "diff --git a/x.py b/x.py\n"
        "index 1111111..2222222 100644\n"
        "--- a/x.py\n"
        "+++ b/x.py\n"
        "@@ -1,2 +0,0 @@\n"
        "-old1\n"
        "-old2\n"
    )
    resp = client.post("/review", json={"diff": only_deletion})
    assert resp.status_code == 400


# ----------------------------- GET /stream ---------------------------------


def test_stream_unknown_task_returns_404(client: TestClient) -> None:
    resp = client.get("/stream/does-not-exist")
    assert resp.status_code == 404


def test_stream_emits_progress_and_complete(client: TestClient) -> None:
    issue = ReviewIssue(
        severity="warning",
        file="app/calc.py",
        line=4,
        message="potential div-by-zero",
        suggestion="check b before dividing",
    )
    plan = {
        "logic": FakeAgent(name="logic", issues=[issue]),
        "security": FakeAgent(name="security"),
    }
    app.dependency_overrides[get_agent_factory] = lambda: _factory_with(plan)

    task_id = _post_review(client, agents=["logic", "security"])
    events = _read_sse(client, task_id)

    progress = [e for e in events if e["event"] == "progress"]
    complete = [e for e in events if e["event"] == "complete"]

    # Two agents → at least one progress event each (running + completed).
    progress_names = {e["data"]["agent_name"] for e in progress}
    assert progress_names == {"logic", "security"}

    # Each agent reaches "completed" status.
    completed_statuses = [
        e["data"]
        for e in progress
        if e["data"]["status"] == "completed"
    ]
    assert {p["agent_name"] for p in completed_statuses} == {
        "logic",
        "security",
    }

    # Exactly one complete event with the merged issues.
    assert len(complete) == 1
    body = complete[0]["data"]
    assert body["failed_agents"] == []
    assert len(body["issues"]) == 1
    assert body["issues"][0]["message"] == "potential div-by-zero"
    assert "Code Review Report" in body["full_report"]


def test_stream_reports_failed_agent_without_blocking_peers(
    client: TestClient,
) -> None:
    plan = {
        "logic": FakeAgent(name="logic"),
        "security": FakeAgent(
            name="security", raise_exc=RuntimeError("boom")
        ),
    }
    app.dependency_overrides[get_agent_factory] = lambda: _factory_with(plan)

    task_id = _post_review(client, agents=["logic", "security"])
    events = _read_sse(client, task_id)

    progress = [e for e in events if e["event"] == "progress"]
    complete = [e for e in events if e["event"] == "complete"]

    failed = [
        e["data"]
        for e in progress
        if e["data"]["status"] == "failed"
    ]
    completed = [
        e["data"]
        for e in progress
        if e["data"]["status"] == "completed"
    ]
    assert {f["agent_name"] for f in failed} == {"security"}
    assert {c["agent_name"] for c in completed} == {"logic"}
    assert "boom" in failed[0]["error"]

    assert len(complete) == 1
    assert complete[0]["data"]["failed_agents"] == ["security"]


def test_post_review_via_httpx_async_client() -> None:
    """Acceptance criteria literally calls for ``pytest + httpx``. Drive
    the ASGI app with httpx.AsyncClient (no TestClient layer) so the
    requirement is satisfied unambiguously."""
    app.dependency_overrides[get_agent_factory] = lambda: _basic_factory

    async def _drive() -> dict[str, object]:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(
            transport=transport, base_url="http://testserver"
        ) as ac:
            r = await ac.post(
                "/review",
                json={"diff": SAMPLE_DIFF, "agents": ["logic"]},
            )
            assert r.status_code == 200
            return r.json()

    body = asyncio.run(_drive())
    assert "task_id" in body and isinstance(body["task_id"], str)


def test_stream_replays_history_for_late_subscribers(
    client: TestClient,
) -> None:
    """If the producer finished before the SSE consumer connects, the
    handler must still emit the full event history. This guards the
    cached state path in stream.py."""
    app.dependency_overrides[get_agent_factory] = lambda: _basic_factory
    task_id = _post_review(client, agents=["logic"])

    # Wait briefly so the background task definitely finishes first.
    # TestClient runs everything on one event loop; sleeping inside a
    # separate request gives the background task a chance to drain.
    for _ in range(20):
        state = get_store().get(task_id)
        assert state is not None
        if state.finished:
            break
        # poke the loop via a no-op request
        client.get("/healthz")
    else:
        pytest.fail("background review task did not finish in time")

    events = _read_sse(client, task_id)
    assert any(e["event"] == "complete" for e in events)
    assert any(e["event"] == "progress" for e in events)
