from __future__ import annotations

from typing import Any, Optional

from . import common

CALL_SITE = "litellm.completion"

_original_sync: Optional[Any] = None
_original_async: Optional[Any] = None
_patched = False


def patch_litellm() -> bool:
    """Record `litellm.completion` / `litellm.acompletion` (module-level functions).

    litellm fronts 100+ providers and is what CrewAI, smolagents, AutoGen-style
    stacks and many hand-rolled agents call, so this one patch covers them even
    when they don't go through the OpenAI/Anthropic client classes. Idempotent;
    returns False (no-op) if litellm isn't installed.

    Callers that did `from litellm import completion` BEFORE `agentreplay.init()`
    hold the original function and are not seen -- call init() first.
    """
    global _original_sync, _original_async, _patched
    if _patched:
        return True
    try:
        import litellm
    except ImportError:
        return False

    _original_sync = litellm.completion
    _original_async = litellm.acompletion
    sync_wrapper = common.wrap_sync_create(CALL_SITE, lambda _self, *a, **k: _original_sync(*a, **k))
    async_wrapper = common.wrap_async_create(CALL_SITE, lambda _self, *a, **k: _original_async(*a, **k))

    def completion(*args: Any, **kwargs: Any) -> Any:
        return sync_wrapper(None, *args, **kwargs)

    async def acompletion(*args: Any, **kwargs: Any) -> Any:
        return await async_wrapper(None, *args, **kwargs)

    litellm.completion = completion
    litellm.acompletion = acompletion
    _patched = True
    return True


def unpatch_litellm() -> None:
    global _patched
    if not _patched:
        return
    import litellm

    litellm.completion = _original_sync
    litellm.acompletion = _original_async
    _patched = False
