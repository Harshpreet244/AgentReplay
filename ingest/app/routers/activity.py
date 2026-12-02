"""Hour-by-hour activity for the viewer dashboard.

An SDK `init()` is one run id for the whole process, so a long-lived agent (a
server, a bot) records weeks of work under a single run. Bucketing by *run*
would put all of it in one row; these endpoints bucket by *span start time*
instead, so every hour of an agent's life is its own browsable unit.

Buckets are aligned to the caller's local hours (`tz_offset_minutes`, minutes
east of UTC, e.g. 330 for IST) so "10:00-11:00" means the viewer's 10:00 even for
half-hour zones. One offset applies to the whole window (DST changes inside a
window are not modelled).
"""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..db import get_db
from ..deps import get_current_project
from ..models import Project, Run, SpanModel

router = APIRouter(tags=["activity"])

MAX_SPANS_SCANNED = 50_000
MAX_HOURS_WINDOW = 31 * 24
HOUR_MS = 3_600_000


def _aware(value: datetime) -> datetime:
    return value if value.tzinfo is not None else value.replace(tzinfo=timezone.utc)


def _ms(value: datetime) -> int:
    return int(_aware(value).timestamp() * 1000)


def _iso(ms: int) -> str:
    return datetime.fromtimestamp(ms / 1000, tz=timezone.utc).isoformat().replace("+00:00", "Z")


class HourBucket(BaseModel):
    hour_start: datetime
    spans: int
    llm_calls: int
    tool_calls: int
    error_spans: int
    runs: int


class HoursOut(BaseModel):
    buckets: List[HourBucket]
    scanned_spans: int
    truncated: bool


class HourRun(BaseModel):
    run_id: str
    status: str
    agent_version: Optional[str]
    framework: Optional[str]
    failure_class: Optional[str]
    spans: int
    error_spans: int
    first_at: datetime
    last_at: datetime


class BreakdownItem(BaseModel):
    type: str
    name: str
    count: int
    errors: int
    avg_ms: float
    max_ms: float


class HourError(BaseModel):
    span_id: str
    run_id: str
    type: str
    name: str
    at: datetime
    error: Dict[str, Any]


class HourDetailOut(BaseModel):
    start: datetime
    end: datetime
    spans: int
    llm_calls: int
    tool_calls: int
    error_spans: int
    runs: List[HourRun]
    breakdown: List[BreakdownItem]
    errors: List[HourError]
    per_minute: List[int]
    scanned_spans: int
    truncated: bool


def _window(start: datetime, end: datetime, max_hours: int) -> "tuple[datetime, datetime]":
    start, end = _aware(start), _aware(end)
    if end <= start:
        raise HTTPException(422, "end must be after start")
    if end - start > timedelta(hours=max_hours):
        raise HTTPException(422, f"window is limited to {max_hours} hours")
    return start, end


async def _spans_in_window(db: AsyncSession, project_id: str, start: datetime, end: datetime):
    stmt = (
        select(
            SpanModel.id,
            SpanModel.run_id,
            SpanModel.type,
            SpanModel.name,
            SpanModel.started_at,
            SpanModel.duration_ms,
            SpanModel.error,
        )
        .join(Run, Run.id == SpanModel.run_id)
        .where(Run.project_id == project_id, SpanModel.started_at >= start, SpanModel.started_at < end)
        .order_by(SpanModel.started_at)
        .limit(MAX_SPANS_SCANNED + 1)
    )
    rows = (await db.execute(stmt)).all()
    truncated = len(rows) > MAX_SPANS_SCANNED
    return rows[:MAX_SPANS_SCANNED], truncated


@router.get("/v1/activity/hours", response_model=HoursOut)
async def activity_by_hour(
    start: datetime = Query(...),
    end: datetime = Query(...),
    tz_offset_minutes: int = Query(default=0, ge=-840, le=840),
    project: Project = Depends(get_current_project),
    db: AsyncSession = Depends(get_db),
) -> HoursOut:
    """Per-hour counts of the project's spans (only non-empty hours are returned)."""
    start, end = _window(start, end, MAX_HOURS_WINDOW)
    rows, truncated = await _spans_in_window(db, project.id, start, end)

    offset_ms = tz_offset_minutes * 60_000
    agg: Dict[int, Dict[str, Any]] = {}
    for _id, run_id, type_, _name, started_at, _dur, error in rows:
        key = (_ms(started_at) + offset_ms) // HOUR_MS
        b = agg.setdefault(key, {"spans": 0, "llm": 0, "tool": 0, "err": 0, "runs": set()})
        b["spans"] += 1
        b["llm"] += type_ == "llm"
        b["tool"] += type_ == "tool"
        b["err"] += bool(error)
        b["runs"].add(run_id)

    buckets = [
        HourBucket(
            hour_start=datetime.fromtimestamp((key * HOUR_MS - offset_ms) / 1000, tz=timezone.utc),
            spans=b["spans"],
            llm_calls=b["llm"],
            tool_calls=b["tool"],
            error_spans=b["err"],
            runs=len(b["runs"]),
        )
        for key, b in sorted(agg.items())
    ]
    return HoursOut(buckets=buckets, scanned_spans=len(rows), truncated=truncated)


@router.get("/v1/activity/window", response_model=HourDetailOut)
async def activity_window(
    start: datetime = Query(...),
    end: datetime = Query(...),
    project: Project = Depends(get_current_project),
    db: AsyncSession = Depends(get_db),
) -> HourDetailOut:
    """Everything that happened in one window (the dashboard passes one hour)."""
    start, end = _window(start, end, 24)
    rows, truncated = await _spans_in_window(db, project.id, start, end)

    run_ids = {r[1] for r in rows}
    run_meta: Dict[str, Run] = {}
    if run_ids:
        found = await db.execute(select(Run).where(Run.project_id == project.id, Run.id.in_(run_ids)))
        run_meta = {r.id: r for r in found.scalars().all()}

    per_run: Dict[str, Dict[str, Any]] = {}
    groups: Dict["tuple[str, str]", Dict[str, Any]] = {}
    errors: List[HourError] = []
    n_minutes = max(1, min(120, int((end - start).total_seconds() // 60) or 1))
    per_minute = [0] * n_minutes
    llm = tool = err_total = 0
    start_ms = _ms(start)

    for span_id, run_id, type_, name, started_at, duration_ms, error in rows:
        at = _aware(started_at)
        llm += type_ == "llm"
        tool += type_ == "tool"
        err_total += bool(error)
        per_minute[min(n_minutes - 1, max(0, (_ms(at) - start_ms) // 60_000))] += 1

        r = per_run.setdefault(run_id, {"spans": 0, "err": 0, "first": at, "last": at})
        r["spans"] += 1
        r["err"] += bool(error)
        r["first"], r["last"] = min(r["first"], at), max(r["last"], at)

        g = groups.setdefault((type_, name), {"count": 0, "err": 0, "sum": 0.0, "max": 0.0})
        g["count"] += 1
        g["err"] += bool(error)
        g["sum"] += duration_ms or 0.0
        g["max"] = max(g["max"], duration_ms or 0.0)

        if error and len(errors) < 25:
            errors.append(
                HourError(
                    span_id=span_id, run_id=run_id, type=type_, name=name, at=at,
                    error=error if isinstance(error, dict) else {"message": str(error)},
                )
            )

    runs = [
        HourRun(
            run_id=rid,
            status=(run_meta[rid].status if rid in run_meta else "ok"),
            agent_version=run_meta[rid].agent_version if rid in run_meta else None,
            framework=run_meta[rid].framework if rid in run_meta else None,
            failure_class=run_meta[rid].failure_class if rid in run_meta else None,
            spans=r["spans"],
            error_spans=r["err"],
            first_at=r["first"],
            last_at=r["last"],
        )
        for rid, r in sorted(per_run.items(), key=lambda kv: kv[1]["first"])
    ]
    breakdown = sorted(
        (
            BreakdownItem(
                type=t, name=n, count=g["count"], errors=g["err"],
                avg_ms=round(g["sum"] / g["count"], 1), max_ms=round(g["max"], 1),
            )
            for (t, n), g in groups.items()
        ),
        key=lambda i: (-i.count, i.name),
    )
    return HourDetailOut(
        start=start, end=end, spans=len(rows), llm_calls=llm, tool_calls=tool, error_spans=err_total,
        runs=runs, breakdown=breakdown, errors=errors, per_minute=per_minute,
        scanned_spans=len(rows), truncated=truncated,
    )
