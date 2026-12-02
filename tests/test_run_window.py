from __future__ import annotations

import pytest

import agentreplay
from agentreplay import _state
from agentreplay.exceptions import ConfigurationError


def test_default_is_one_run_per_init():
    agentreplay.init(enabled=False)
    assert agentreplay.get_run_id() == agentreplay.get_run_id()


def test_hour_window_rotates_run_id_each_hour(monkeypatch):
    agentreplay.init(enabled=False, run_window="hour")
    now = [1_700_000_000.0]
    monkeypatch.setattr(_state.time, "time", lambda: now[0])
    first = agentreplay.get_run_id()
    now[0] += 600  # same hour (1_700_000_000 % 3600 = 800 -> +600 stays inside)
    assert agentreplay.get_run_id() == first
    now[0] += 3600
    assert agentreplay.get_run_id() != first


def test_env_var_and_validation(monkeypatch):
    monkeypatch.setenv("AGENTREPLAY_RUN_WINDOW", "hour")
    assert agentreplay.init(enabled=False).run_window == "hour"
    with pytest.raises(ConfigurationError):
        agentreplay.init(enabled=False, run_window="week")
