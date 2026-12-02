"""LangChain `BaseTool` auto-wrap (CLAUDE.md §3.3 Layer 3).

Records one `type="tool"` span per `BaseTool.run`/`arun` call -- i.e. every
tool a LangChain/LangGraph agent executes -- with no `@agentreplay.tool`
needed, and routes the call through the same machinery as the decorator, so
strict/regression replay serve it from the recording (the real tool body
never runs) and an installed scope guard can allow/deny it.

    import agentreplay
    agentreplay.init()          # patches this automatically if langchain-core is installed

Only the tool's logical input (the `tool_input` argument) is recorded and
fingerprinted -- not callbacks/config/run ids, which differ on every call and
would break replay matching. If you ALSO decorate the tool's function with
`@agentreplay.tool`, you'll get two nested spans for it; use one or the other.
"""

from __future__ import annotations

from typing import Any, Optional

_original_run: Optional[Any] = None
_original_arun: Optional[Any] = None
_patched = False

_TOOL_MESSAGE_MARKER = "__agentreplay_langchain_toolmessage__"


def _encode(result: Any) -> Any:
    """ToolMessage (returned when invoked with a tool call) -> marker dict, so replay can rebuild it."""
    try:
        from langchain_core.messages import ToolMessage
    except ImportError:  # pragma: no cover
        return result
    if isinstance(result, ToolMessage):
        return {
            _TOOL_MESSAGE_MARKER: True,
            "content": result.content,
            "tool_call_id": result.tool_call_id,
            "name": result.name,
            "status": getattr(result, "status", "success"),
            "artifact": getattr(result, "artifact", None),
        }
    return result


def _decode(result: Any) -> Any:
    if isinstance(result, dict) and result.get(_TOOL_MESSAGE_MARKER):
        from langchain_core.messages import ToolMessage

        return ToolMessage(
            content=result.get("content", ""),
            tool_call_id=result.get("tool_call_id") or "",
            name=result.get("name"),
            status=result.get("status") or "success",
            artifact=result.get("artifact"),
        )
    return result


def patch_langchain_tools() -> bool:
    """Idempotent. Returns False (no-op) if langchain-core isn't installed."""
    global _original_run, _original_arun, _patched
    if _patched:
        return True
    try:
        from langchain_core.tools import BaseTool
    except ImportError:
        return False

    from ..tool import tool as _tool

    _original_run = BaseTool.run
    _original_arun = BaseTool.arun
    orig_run, orig_arun = _original_run, _original_arun

    def run(self: Any, tool_input: Any, *args: Any, **kwargs: Any) -> Any:
        def call(logical_input: Any) -> Any:
            return _encode(orig_run(self, tool_input, *args, **kwargs))

        return _decode(_tool(name=self.name)(call)(tool_input))

    async def arun(self: Any, tool_input: Any, *args: Any, **kwargs: Any) -> Any:
        async def call(logical_input: Any) -> Any:
            return _encode(await orig_arun(self, tool_input, *args, **kwargs))

        return _decode(await _tool(name=self.name)(call)(tool_input))

    BaseTool.run = run  # type: ignore[method-assign]
    BaseTool.arun = arun  # type: ignore[method-assign]
    _patched = True
    return True


def unpatch_langchain_tools() -> None:
    global _patched
    if not _patched:
        return
    from langchain_core.tools import BaseTool

    BaseTool.run = _original_run  # type: ignore[method-assign]
    BaseTool.arun = _original_arun  # type: ignore[method-assign]
    _patched = False
