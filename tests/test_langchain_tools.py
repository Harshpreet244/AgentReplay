from __future__ import annotations

import pytest

pytest.importorskip("langchain_core")

import agentreplay
from agentreplay import _state
from agentreplay.adapters import langchain as lc


@pytest.fixture
def recorded():
    agentreplay.init(api_key="ar_test", enabled=True, flush_interval=3600)
    exporter = _state.get_exporter()
    yield
    agentreplay.shutdown()
    lc.unpatch_langchain_tools()


def _tool_spans():
    return [s for s in agentreplay.get_recorded_spans() if s.type == "tool"]


def test_basetool_run_is_recorded_without_decorator(recorded):
    from langchain_core.tools import tool

    @tool
    def add(a: int, b: int) -> int:
        """add"""
        return a + b

    assert add.invoke({"a": 2, "b": 3}) == 5
    spans = _tool_spans()
    assert [s.name for s in spans] == ["add"]
    assert spans[0].output == 5


def test_tool_error_is_recorded_and_reraised(recorded):
    from langchain_core.tools import tool

    @tool
    def boom(x: int) -> int:
        """boom"""
        raise ValueError("nope")

    with pytest.raises(ValueError):
        boom.invoke({"x": 1})
    (span,) = _tool_spans()
    assert span.error and span.error["type"] == "ValueError"


@pytest.mark.asyncio
async def test_async_tool_recorded(recorded):
    from langchain_core.tools import tool

    @tool
    async def fetch(u: str) -> str:
        """fetch"""
        return u.upper()

    assert await fetch.ainvoke({"u": "x"}) == "X"
    assert [s.name for s in _tool_spans()] == ["fetch"]


def test_tool_call_returns_toolmessage_and_roundtrips(recorded):
    from langchain_core.messages import ToolMessage
    from langchain_core.tools import tool

    @tool
    def echo(t: str) -> str:
        """echo"""
        return t

    msg = echo.invoke({"name": "echo", "args": {"t": "hi"}, "id": "call_1", "type": "tool_call"})
    assert isinstance(msg, ToolMessage) and msg.content == "hi"
    encoded = lc._encode(msg)
    decoded = lc._decode(encoded)
    assert isinstance(decoded, ToolMessage)
    assert decoded.tool_call_id == "call_1" and decoded.content == "hi"


def test_unpatch_restores(recorded):
    from langchain_core.tools import BaseTool

    patched = BaseTool.run
    lc.unpatch_langchain_tools()
    assert BaseTool.run is not patched


def test_replay_serves_recorded_output_and_never_runs_body(recorded):
    from datetime import datetime, timezone

    from langchain_core.tools import tool

    from agentreplay.fingerprint import compute_fingerprint
    from agentreplay.replay import replay_mode
    from agentreplay.span import Span
    from agentreplay.tool import _build_tool_payload

    ran = []

    @tool
    def lookup(q: str) -> str:
        """lookup"""
        ran.append(q)
        return "LIVE"

    payload = _build_tool_payload(({"q": "x"},), {})
    span = Span(
        id="s1", run_id="r1", parent_id=None, type="tool", name="lookup",
        input=payload, output="RECORDED", error=None,
        started_at=datetime(2026, 1, 1, tzinfo=timezone.utc), duration_ms=1.0,
        fingerprint=compute_fingerprint({"tool": "lookup", "input": payload}),
    )
    with replay_mode([span]):
        assert lookup.invoke({"q": "x"}) == "RECORDED"
    assert ran == []
