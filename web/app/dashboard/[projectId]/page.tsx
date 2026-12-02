import { ArrowLeft, ChevronLeft, ChevronRight } from "lucide-react";
import { cookies } from "next/headers";
import Link from "next/link";
import { notFound } from "next/navigation";

import { AutoRefresh } from "@/components/auto-refresh";
import { HourlyChart } from "@/components/hourly-chart";
import { Quickstart } from "@/components/quickstart";
import { RememberProject } from "@/components/remember-project";
import { RunsTable } from "@/components/runs-table";
import { TimezoneSync } from "@/components/timezone-sync";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import {
  DAY_MS,
  TZ_COOKIE,
  currentTimeMs,
  buildHourGrid,
  dateLabel,
  dayKey,
  offsetLabel,
  parseOffset,
  resolveDay,
  totals,
} from "@/lib/activity";
import { getActivityHours, getRuns } from "@/lib/api";
import { getViewerContext } from "@/lib/viewer";

function Stat({ label, value, tone }: { label: string; value: number | string; tone?: "bad" }) {
  return (
    <Card size="sm">
      <CardContent className="flex flex-col gap-1">
        <span className={`font-mono text-2xl font-semibold ${tone === "bad" && value !== 0 ? "text-status-failure" : ""}`}>
          {value}
        </span>
        <span className="text-xs text-muted-foreground">{label}</span>
      </CardContent>
    </Card>
  );
}

export default async function AgentDashboardPage({
  params,
  searchParams,
}: {
  params: Promise<{ projectId: string }>;
  searchParams: Promise<{ day?: string }>;
}) {
  const { projectId } = await params;
  const { day: dayParam } = await searchParams;
  const { email, projects, active } = await getViewerContext();
  const project = projects.find((p) => p.id === projectId);
  if (!project) notFound();

  const scope = { email, projectId };
  const offset = parseOffset((await cookies()).get(TZ_COOKIE)?.value);
  const nowMs = currentTimeMs();
  const day = resolveDay(dayParam, offset, nowMs);

  // One request covers the selected day and the 6 days before it (the week strip).
  const weekStart = day.endMs - 7 * DAY_MS;
  const [hours, runs] = await Promise.all([
    getActivityHours(scope, weekStart, day.endMs, offset),
    getRuns(scope, 50),
  ]);

  const cells = buildHourGrid(hours.buckets, day.startMs);
  const t = totals(cells);
  const week = Array.from({ length: 7 }, (_, i) => {
    const start = weekStart + i * DAY_MS;
    const dayCells = buildHourGrid(hours.buckets, start);
    return { key: dayKey(start, offset), start, ...totals(dayCells) };
  });
  const hasAnyData = hours.buckets.length > 0 || runs.length > 0;
  const hrefFor = (startMs: number) => `/dashboard/${projectId}/hour?start=${startMs}`;

  return (
    <main className="mx-auto flex w-full max-w-6xl flex-1 flex-col gap-4 px-6 py-10">
      <TimezoneSync current={offset} />
      {active?.id !== projectId && <RememberProject projectId={projectId} />}
      {!hasAnyData && <AutoRefresh intervalMs={5000} />}

      <div>
        <Link href="/" className="inline-flex items-center gap-1.5 text-sm text-muted-foreground hover:text-foreground">
          <ArrowLeft className="size-3.5" />
          Your agents
        </Link>
      </div>

      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-lg font-semibold">{project.name}</h1>
          <p className="text-sm text-muted-foreground">
            Activity by hour · times in {offsetLabel(offset)}
          </p>
        </div>
        <div className="flex items-center gap-2">
          <Link
            href={`?day=${day.prev}`}
            aria-label="Previous day"
            className="rounded-md border border-border p-1.5 text-muted-foreground hover:text-foreground"
          >
            <ChevronLeft className="size-4" />
          </Link>
          <form method="get" className="flex items-center gap-2">
            <input
              type="date"
              name="day"
              defaultValue={day.key}
              max={dayKey(nowMs, offset)}
              aria-label="Day"
              className="h-8 rounded-md border border-border bg-background px-2 font-mono text-xs"
            />
            <button type="submit" className="h-8 rounded-md border border-border px-2.5 text-xs hover:bg-muted">
              Go
            </button>
          </form>
          {day.next ? (
            <Link
              href={`?day=${day.next}`}
              aria-label="Next day"
              className="rounded-md border border-border p-1.5 text-muted-foreground hover:text-foreground"
            >
              <ChevronRight className="size-4" />
            </Link>
          ) : (
            <span className="rounded-md border border-border p-1.5 text-muted-foreground/40">
              <ChevronRight className="size-4" />
            </span>
          )}
        </div>
      </div>

      {!hasAnyData ? (
        <Quickstart projectName={project.name} keyPrefix={project.api_key_prefix} />
      ) : (
        <>
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-5">
            <Stat label={`Spans · ${dateLabel(day.startMs, offset)}`} value={t.spans} />
            <Stat label="LLM calls" value={t.llm} />
            <Stat label="Tool calls" value={t.tool} />
            <Stat label="Errors" value={t.errors} tone="bad" />
            <Stat label="Active hours" value={`${t.activeHours}/24`} />
          </div>

          <Card>
            <CardHeader>
              <CardTitle>Every hour of {dateLabel(day.startMs, offset)}</CardTitle>
              <p className="text-xs text-muted-foreground">
                Each bar is one hour — click it to open that hour&apos;s runs, tool calls and errors.
                {hours.truncated && " Showing the most recent 50,000 spans only."}
              </p>
            </CardHeader>
            <CardContent>
              <HourlyChart cells={cells} offsetMin={offset} hrefFor={hrefFor} nowMs={nowMs} />
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle>Last 7 days</CardTitle>
            </CardHeader>
            <CardContent className="grid grid-cols-7 gap-2">
              {week.map((d) => (
                <Link
                  key={d.key}
                  href={`?day=${d.key}`}
                  className={`flex flex-col gap-0.5 rounded-md border px-2 py-2 text-center transition-colors hover:bg-muted/50 ${
                    d.key === day.key ? "border-foreground/40 bg-muted/50" : "border-border"
                  }`}
                >
                  <span className="text-[0.65rem] text-muted-foreground">{dateLabel(d.start, offset)}</span>
                  <span className="font-mono text-sm font-medium">{d.spans}</span>
                  <span className={`font-mono text-[0.65rem] ${d.errors ? "text-status-failure" : "text-muted-foreground"}`}>
                    {d.errors ? `${d.errors} err` : `${d.activeHours}h active`}
                  </span>
                </Link>
              ))}
            </CardContent>
          </Card>

          <div>
            <h2 className="mb-2 text-sm font-medium">Recent runs</h2>
            {runs.length === 0 ? (
              <p className="text-xs text-muted-foreground">No run records yet.</p>
            ) : (
              <RunsTable runs={runs} />
            )}
            <p className="mt-2 text-xs text-muted-foreground">
              A long-lived agent keeps one run for its whole process. Start it with{" "}
              <code className="font-mono">agentreplay.init(run_window=&quot;hour&quot;)</code> to get a fresh run every hour.
            </p>
          </div>
        </>
      )}
    </main>
  );
}
