import assert from "node:assert/strict";
import test from "node:test";

import {
  HOUR_MS,
  buildHourGrid,
  dayKey,
  hourRangeLabel,
  offsetLabel,
  parseOffset,
  parseStartMs,
  resolveDay,
  totals,
} from "../activity.ts";

const IST = 330;
// 2026-11-07T10:20:00Z = 15:50 IST
const NOW = Date.UTC(2026, 10, 7, 10, 20);

test("offset cookie is validated", () => {
  assert.equal(parseOffset("330"), 330);
  assert.equal(parseOffset("-300"), -300);
  assert.equal(parseOffset("abc"), 0);
  assert.equal(parseOffset("99999"), 0);
  assert.equal(parseOffset(undefined), 0);
});

test("day windows follow the local calendar, not UTC", () => {
  const d = resolveDay(undefined, IST, NOW);
  assert.equal(d.key, "2026-11-07");
  assert.equal(d.startMs, Date.UTC(2026, 10, 6, 18, 30)); // local midnight = 18:30Z the day before
  assert.equal(d.endMs - d.startMs, 24 * HOUR_MS);
  assert.equal(d.prev, "2026-11-06");
  assert.equal(d.next, null);
  assert.ok(d.isToday);

  const past = resolveDay("2026-11-05", IST, NOW);
  assert.equal(past.next, "2026-11-06");
  assert.ok(!past.isToday);
  // garbage falls back to today
  assert.equal(resolveDay("2026-13-99", IST, NOW).key, "2026-11-07");
  assert.equal(dayKey(NOW, 0), "2026-11-07");
});

test("hour grid fills the gaps and totals add up", () => {
  const day = resolveDay(undefined, IST, NOW);
  const nineAm = day.startMs + 9 * HOUR_MS;
  const grid = buildHourGrid(
    [
      { hour_start: new Date(nineAm).toISOString(), spans: 4, llm_calls: 3, tool_calls: 1, error_spans: 1, runs: 1 },
      { hour_start: new Date(nineAm + 2 * HOUR_MS).toISOString(), spans: 6, llm_calls: 2, tool_calls: 4, error_spans: 0, runs: 2 },
    ],
    day.startMs
  );
  assert.equal(grid.length, 24);
  assert.equal(grid[9].spans, 4);
  assert.equal(grid[10].spans, 0);
  assert.deepEqual(totals(grid), { spans: 10, llm: 5, tool: 5, errors: 1, activeHours: 2 });
});

test("labels", () => {
  const start = Date.UTC(2026, 10, 7, 9, 30); // 15:00 IST
  assert.equal(hourRangeLabel(start, IST), "Sat 7 Nov, 15:00–16:00");
  assert.equal(offsetLabel(IST), "UTC+05:30");
  assert.equal(offsetLabel(-300), "UTC-05:00");
  assert.equal(parseStartMs("1794043800000"), 1794043800000);
  assert.equal(parseStartMs("2026-11-07"), null);
});
