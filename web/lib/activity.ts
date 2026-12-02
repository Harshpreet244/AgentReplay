/**
 * Hour/day arithmetic for the activity dashboard. Everything is plain integer
 * math on a fixed `offsetMin` (minutes east of UTC, from the `ar_tz` cookie), so
 * server and client always agree on labels and there is no Intl/hydration drift.
 */

export const TZ_COOKIE = "ar_tz";
export const HOUR_MS = 3_600_000;
export const DAY_MS = 24 * HOUR_MS;

export interface HourCell {
  startMs: number;
  spans: number;
  llm: number;
  tool: number;
  errors: number;
  runs: number;
}

export interface BucketLike {
  hour_start: string;
  spans: number;
  llm_calls: number;
  tool_calls: number;
  error_spans: number;
  runs: number;
}

export function parseOffset(value: string | undefined): number {
  const n = Number(value);
  return Number.isInteger(n) && n >= -840 && n <= 840 ? n : 0;
}

const pad = (n: number) => String(n).padStart(2, "0");

/** A Date whose UTC fields read as the local wall clock for `offsetMin`. */
function wall(ms: number, offsetMin: number): Date {
  return new Date(ms + offsetMin * 60_000);
}

export function dayKey(ms: number, offsetMin: number): string {
  const d = wall(ms, offsetMin);
  return `${d.getUTCFullYear()}-${pad(d.getUTCMonth() + 1)}-${pad(d.getUTCDate())}`;
}

/** UTC ms of local midnight for a `YYYY-MM-DD` key, or null if malformed. */
export function dayStartMs(key: string | undefined, offsetMin: number): number | null {
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(key ?? "");
  if (!m) return null;
  const utc = Date.UTC(Number(m[1]), Number(m[2]) - 1, Number(m[3]));
  return dayKey(utc - offsetMin * 60_000, offsetMin) === key ? utc - offsetMin * 60_000 : null;
}

export interface DayWindow {
  key: string;
  startMs: number;
  endMs: number;
  prev: string;
  next: string | null; // null when this is today (or later)
  isToday: boolean;
}

export function resolveDay(key: string | undefined, offsetMin: number, nowMs: number): DayWindow {
  const today = dayKey(nowMs, offsetMin);
  const start = dayStartMs(key, offsetMin) ?? dayStartMs(today, offsetMin)!;
  const k = dayKey(start, offsetMin);
  return {
    key: k,
    startMs: start,
    endMs: start + DAY_MS,
    prev: dayKey(start - DAY_MS, offsetMin),
    next: k >= today ? null : dayKey(start + DAY_MS, offsetMin),
    isToday: k === today,
  };
}

/** Hour grid for [startMs, startMs + hours*1h), filling hours with no spans with zeros. */
export function buildHourGrid(buckets: BucketLike[], startMs: number, hours = 24): HourCell[] {
  const byStart = new Map<number, BucketLike>();
  for (const b of buckets) byStart.set(new Date(b.hour_start).getTime(), b);
  return Array.from({ length: hours }, (_, i) => {
    const s = startMs + i * HOUR_MS;
    const b = byStart.get(s);
    return {
      startMs: s,
      spans: b?.spans ?? 0,
      llm: b?.llm_calls ?? 0,
      tool: b?.tool_calls ?? 0,
      errors: b?.error_spans ?? 0,
      runs: b?.runs ?? 0,
    };
  });
}

export function totals(cells: HourCell[]) {
  return cells.reduce(
    (t, c) => ({
      spans: t.spans + c.spans,
      llm: t.llm + c.llm,
      tool: t.tool + c.tool,
      errors: t.errors + c.errors,
      activeHours: t.activeHours + (c.spans > 0 ? 1 : 0),
    }),
    { spans: 0, llm: 0, tool: 0, errors: 0, activeHours: 0 }
  );
}

/** "15:00" */
export function hourLabel(ms: number, offsetMin: number): string {
  const d = wall(ms, offsetMin);
  return `${pad(d.getUTCHours())}:${pad(d.getUTCMinutes())}`;
}

const DOW = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
const MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

/** "Sat 7 Nov" */
export function dateLabel(ms: number, offsetMin: number): string {
  const d = wall(ms, offsetMin);
  return `${DOW[d.getUTCDay()]} ${d.getUTCDate()} ${MON[d.getUTCMonth()]}`;
}

/** "Sat 7 Nov, 15:00–16:00" */
export function hourRangeLabel(startMs: number, offsetMin: number): string {
  return `${dateLabel(startMs, offsetMin)}, ${hourLabel(startMs, offsetMin)}–${hourLabel(startMs + HOUR_MS, offsetMin)}`;
}

/** "UTC+05:30" */
export function offsetLabel(offsetMin: number): string {
  const sign = offsetMin < 0 ? "-" : "+";
  const abs = Math.abs(offsetMin);
  return `UTC${sign}${pad(Math.floor(abs / 60))}:${pad(abs % 60)}`;
}

/** Parse the `?start=` ms param of the hour page; null if not a plain integer. */
export function parseStartMs(value: string | undefined): number | null {
  if (!value || !/^\d{10,14}$/.test(value)) return null;
  return Number(value);
}

/** Start (UTC ms) of the local hour containing `nowMs`. */
export function currentHourStart(nowMs: number, offsetMin: number): number {
  const off = offsetMin * 60_000;
  return Math.floor((nowMs + off) / HOUR_MS) * HOUR_MS - off;
}

/** Wall clock for server components (kept out of render bodies for the react-hooks/purity lint). */
export function currentTimeMs(): number {
  return Date.now();
}
