"""Make an entrypoint's own `agentreplay.init()` a no-op for recording while replaying/testing."""

from __future__ import annotations

import functools

from .. import _state
from contextlib import contextmanager
from typing import Any, Iterator


@contextmanager
def suppress_live_init() -> Iterator[None]:
    """Force any `agentreplay.init()` call the entrypoint makes to `enabled=False`.

    Every example agent in this repo calls `agentreplay.init()` itself
    (the normal pattern for an instrumented agent). Without this, that call
    would, inside a `replay_mode()` block: (1) require real `api_key`/
    `project_id` credentials even though replay needs none, and (2), worst
    case, if `enabled=True` and credentials happen to be present (e.g. a
    stale `.env`), actually start a background exporter and silently
    re-record the replayed calls as a brand-new live run. Forcing
    `enabled=False` sidesteps both: no credential requirement, no exporter.
    `agentreplay.get_run_id()`/`agentreplay.checkpoint()` etc. still work
    normally during the entrypoint, since `init()` still sets `_state`'s
    config/run_id either way.

    (The third original risk this used to carry alone — `init()`'s
    `patching.patch_all()` re-wrapping the LLM client classes with a
    recording wrapper *on top of* replay's — is now also independently
    guarded at the source: `patching.patch_all()` itself no-ops while a
    replay session is active, see its docstring. That fix covers
    `replay_run()`/`replay_run_from_file()` being used as a library call
    inside a longer-lived process too, not just this CLI's one-shot
    lifecycle — previously a documented gap, PROGRESS.md "Day 3 pendings".)
    """
    import agentreplay as _agentreplay

    original_init = _agentreplay.init

    @functools.wraps(original_init)
    def _safe_init(*args: Any, **kwargs: Any) -> Any:
        kwargs["enabled"] = False
        return original_init(*args, **kwargs)

    _agentreplay.init = _safe_init  # type: ignore[assignment]
    _state.suppress_init(+1)  # also covers `from agentreplay import init` callers
    try:
        yield
    finally:
        _state.suppress_init(-1)
        _agentreplay.init = original_init  # type: ignore[assignment]
