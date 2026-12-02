from __future__ import annotations

from datetime import datetime, timezone

from .conftest import OTHER_API_KEY, OWNER_EMAIL, TEST_PROJECT_ID, auth_headers, viewer_headers
from .test_spans import _span


def _at(h: int, m: int = 0, day: int = 7) -> datetime:
    return datetime(2026, 11, day, h, m, tzinfo=timezone.utc)


async def _ingest(client, spans, headers=None):
    resp = await client.post(
        "/v1/spans", json={"project_id": TEST_PROJECT_ID, "spans": spans}, headers=headers or auth_headers()
    )
    assert resp.status_code == 202, resp.text


def _q(start, end, **extra):
    return {"start": start.isoformat(), "end": end.isoformat(), **extra}


async def test_hours_split_one_long_run_into_hourly_buckets(client):
    # ONE run id (a long-lived process) spanning three hours
    await _ingest(client, [
        _span(run_id="proc", started_at=_at(9, 5)),
        _span(run_id="proc", started_at=_at(9, 50), type_="tool", name="search"),
        _span(run_id="proc", started_at=_at(11, 1), error={"type": "X", "message": "boom"}),
    ])
    resp = await client.get("/v1/activity/hours", params=_q(_at(0), _at(23)), headers=auth_headers())
    assert resp.status_code == 200
    buckets = resp.json()["buckets"]
    assert [(b["hour_start"][11:13], b["spans"]) for b in buckets] == [("09", 2), ("11", 1)]
    assert buckets[0]["llm_calls"] == 1 and buckets[0]["tool_calls"] == 1
    assert buckets[1]["error_spans"] == 1
    assert all(b["runs"] == 1 for b in buckets)


async def test_hours_align_to_local_timezone(client):
    # 09:50 UTC is 15:20 IST: with +330 it belongs to the local 15:00 hour (= 09:30 UTC)
    await _ingest(client, [_span(started_at=_at(9, 50))])
    resp = await client.get(
        "/v1/activity/hours", params=_q(_at(0), _at(23), tz_offset_minutes=330), headers=auth_headers()
    )
    (bucket,) = resp.json()["buckets"]
    assert bucket["hour_start"].startswith("2026-11-07T09:30:00")


async def test_window_detail_breakdown_runs_and_errors(client):
    await _ingest(client, [
        _span(run_id="r1", started_at=_at(9, 5), type_="tool", name="lookup", duration_ms=10),
        _span(run_id="r1", started_at=_at(9, 6), type_="tool", name="lookup", duration_ms=30,
              error={"type": "Timeout", "message": "slow"}),
        _span(run_id="r2", started_at=_at(9, 40)),
        _span(run_id="r2", started_at=_at(10, 5)),  # outside the window
    ])
    resp = await client.get("/v1/activity/window", params=_q(_at(9), _at(10)), headers=auth_headers())
    body = resp.json()
    assert body["spans"] == 3 and body["tool_calls"] == 2 and body["llm_calls"] == 1
    assert body["error_spans"] == 1 and len(body["per_minute"]) == 60
    assert body["per_minute"][5] == 1 and body["per_minute"][40] == 1
    assert {r["run_id"] for r in body["runs"]} == {"r1", "r2"}
    lookup = next(i for i in body["breakdown"] if i["name"] == "lookup")
    assert (lookup["count"], lookup["errors"], lookup["avg_ms"], lookup["max_ms"]) == (2, 1, 20.0, 30.0)
    assert body["errors"][0]["error"]["type"] == "Timeout"


async def test_activity_is_tenant_scoped_and_viewer_needs_ownership(client):
    await _ingest(client, [_span(started_at=_at(9, 5))])
    other = await client.get("/v1/activity/hours", params=_q(_at(0), _at(23)), headers=auth_headers(OTHER_API_KEY))
    assert other.json()["buckets"] == []

    mine = await client.get(
        "/v1/activity/hours", params=_q(_at(0), _at(23)), headers=viewer_headers(OWNER_EMAIL, TEST_PROJECT_ID)
    )
    assert len(mine.json()["buckets"]) == 1
    stranger = await client.get(
        "/v1/activity/hours", params=_q(_at(0), _at(23)), headers=viewer_headers("x@example.com", TEST_PROJECT_ID)
    )
    assert stranger.status_code == 404


async def test_window_validation(client):
    bad = await client.get("/v1/activity/window", params=_q(_at(10), _at(9)), headers=auth_headers())
    assert bad.status_code == 422
    huge = await client.get("/v1/activity/window", params=_q(_at(0, day=1), _at(0, day=20)), headers=auth_headers())
    assert huge.status_code == 422
