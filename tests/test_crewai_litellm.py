from __future__ import annotations

from datetime import datetime, timezone

import pytest

import agentreplay
from agentreplay.fingerprint import compute_fingerprint
from agentreplay.patching import litellm_patch
from agentreplay.adapters import crewai as crewai_adapter
from agentreplay.replay import replay_mode
from agentreplay.span import Span
from agentreplay.tool import _build_tool_payload


@pytest.fixture
def recording():
    agentreplay.init(api_key="ar_test", flush_interval=3600)
    yield
    agentreplay.shutdown()
    litellm_patch.unpatch_litellm()
    crewai_adapter.unpatch_crewai_tools()


def _spans(kind):
    return [s for s in agentreplay.get_recorded_spans() if s.type == kind]


def test_litellm_completion_recorded_and_replayed(recording):
    litellm = pytest.importorskip("litellm")
    resp = litellm.completion(model="gpt-4o", messages=[{"role": "user", "content": "hi"}], mock_response="hello")
    assert resp.choices[0].message.content == "hello"
    (span,) = _spans("llm")
    assert span.name == "litellm.completion"
    assert span.input["model"] == "gpt-4o"

    replay_span = Span(
        id="x", run_id="r", parent_id=None, type="llm", name="litellm.completion",
        input=span.input, output=span.output, error=None,
        started_at=datetime(2026, 1, 1, tzinfo=timezone.utc), duration_ms=1.0, fingerprint=span.fingerprint,
    )
    with replay_mode([replay_span]):
        # mock_response is dropped from the recorded request? it's part of kwargs -> same fingerprint
        replayed = litellm.completion(model="gpt-4o", messages=[{"role": "user", "content": "hi"}], mock_response="hello")
    assert replayed.choices[0].message.content == "hello"


def test_litellm_replay_blocks_live_call(recording):
    litellm = pytest.importorskip("litellm")
    from agentreplay.replay import ReplayDivergence

    with replay_mode([]):
        with pytest.raises(ReplayDivergence):
            litellm.completion(model="gpt-4o", messages=[{"role": "user", "content": "never sent"}])


def test_crewai_agent_tool_path_is_recorded(recording):
    pytest.importorskip("crewai")
    from crewai.tools import BaseTool, tool

    @tool("Add numbers")
    def add(a: int, b: int) -> int:
        """Add two ints"""
        return a + b

    structured = add.to_structured_tool()  # what the agent executor actually calls
    assert structured.invoke({"a": 2, "b": 3}) == 5
    (span,) = _spans("tool")
    assert span.name == "Add numbers"
    assert span.output == 5


def test_crewai_replay_never_runs_tool_body(recording):
    pytest.importorskip("crewai")
    from crewai.tools import tool

    ran = []

    @tool("Lookup")
    def lookup(q: str) -> str:
        """Lookup"""
        ran.append(q)
        return "LIVE"

    structured = lookup.to_structured_tool()
    payload = _build_tool_payload(({"q": "x"},), {})
    span = Span(
        id="t", run_id="r", parent_id=None, type="tool", name="Lookup", input=payload,
        output="RECORDED", error=None, started_at=datetime(2026, 1, 1, tzinfo=timezone.utc),
        duration_ms=1.0, fingerprint=compute_fingerprint({"tool": "Lookup", "input": payload}),
    )
    with replay_mode([span]):
        assert structured.invoke({"q": "x"}) == "RECORDED"
    assert ran == []


def test_crewai_direct_run_recorded_once(recording):
    pytest.importorskip("crewai")
    from crewai.tools import tool

    @tool("Echo")
    def echo(t: str) -> str:
        """Echo"""
        return t

    assert echo.run(t="yo") == "yo"
    assert len(_spans("tool")) == 1
