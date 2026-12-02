"""CrewAI tool recording (CLAUDE.md §3.3 Layer 3 / Weeks 2-4 "CrewAI adapter").

CrewAI agents run tools through `CrewStructuredTool.invoke/ainvoke` (which call
the tool's `_run` directly, NOT `BaseTool.run`), while code that calls a tool
by hand uses `BaseTool.run/arun`. Both paths are routed through the same
machinery as `@agentreplay.tool`, so each execution is a `type="tool"` span and
strict/regression replay serves it from the recording (the tool body never
runs). The paths don't overlap, so there are no duplicate spans.

LLM calls need nothing extra: CrewAI's native OpenAI/Anthropic providers go
through those SDK clients and everything else through `litellm`, all of which
`agentreplay.init()` already patches. Call `init()` BEFORE building your Crew.

Don't also decorate a CrewAI tool's `_run` with `@agentreplay.tool` -- you'd
record it twice.
"""

from __future__ import annotations

from typing import Any, List, Optional, Tuple

_patched = False
_saved: List[Tuple[Any, str, Any]] = []


def _logical_input(value: Any) -> Any:
    return value if isinstance(value, (dict, str, list)) else repr(value)


def patch_crewai_tools() -> bool:
    """Idempotent. Returns False (no-op) if crewai isn't installed."""
    global _patched
    if _patched:
        return True
    try:
        from crewai.tools import BaseTool
        from crewai.tools.structured_tool import CrewStructuredTool
    except ImportError:
        return False

    from ..tool import tool as _tool

    def sync_wrapper(orig: Any) -> Any:
        def patched(self: Any, *args: Any, **kwargs: Any) -> Any:
            return _tool(name=self.name)(lambda logical: orig(self, *args, **kwargs))(
                _logical_input(args[0] if args else kwargs.get("input", kwargs))
            )

        return patched

    def async_wrapper(orig: Any) -> Any:
        async def patched(self: Any, *args: Any, **kwargs: Any) -> Any:
            async def call(logical: Any) -> Any:
                return await orig(self, *args, **kwargs)

            return await _tool(name=self.name)(call)(
                _logical_input(args[0] if args else kwargs.get("input", kwargs))
            )

        return patched

    targets = [
        (CrewStructuredTool, "invoke", False),
        (CrewStructuredTool, "ainvoke", True),
        (BaseTool, "run", False),
        (BaseTool, "arun", True),
    ]
    try:  # the `@tool` decorator builds this subclass, which overrides run/arun itself
        from crewai.tools.base_tool import Tool as FunctionTool

        targets += [(FunctionTool, "run", False), (FunctionTool, "arun", True)]
    except ImportError:
        pass
    for cls, attr, is_async in targets:
        if attr not in vars(cls):
            continue
        original = getattr(cls, attr)
        _saved.append((cls, attr, original))
        setattr(cls, attr, async_wrapper(original) if is_async else sync_wrapper(original))
    _patched = True
    return True


def unpatch_crewai_tools() -> None:
    global _patched
    if not _patched:
        return
    for cls, attr, original in _saved:
        setattr(cls, attr, original)
    _saved.clear()
    _patched = False
