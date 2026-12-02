import { Bot } from "lucide-react";
import Link from "next/link";

import { RelativeTime } from "@/components/relative-time";
import { Card, CardContent } from "@/components/ui/card";
import { Tag } from "@/components/ui/tag";
import { type HourCell, totals } from "@/lib/activity";

/** One registered agent: last-24-hours sparkline and headline numbers. */
export function AgentCard({
  id,
  name,
  keyPrefix,
  cells,
  lastActive,
  unavailable,
}: {
  id: string;
  name: string;
  keyPrefix: string | null;
  cells: HourCell[];
  lastActive: string | null;
  unavailable?: boolean;
}) {
  const t = totals(cells);
  const max = Math.max(1, ...cells.map((c) => c.spans));

  return (
    <Link href={`/dashboard/${id}`}>
      <Card className="transition-colors hover:ring-foreground/25">
        <CardContent className="flex flex-col gap-3">
          <div className="flex items-center gap-3">
            <Bot className="size-5 text-muted-foreground" />
            <div className="flex min-w-0 flex-1 flex-col gap-0.5">
              <span className="truncate text-sm font-medium text-foreground">{name}</span>
              <span className="font-mono text-xs text-muted-foreground">{keyPrefix ?? "ar_"}…</span>
            </div>
            {unavailable ? (
              <Tag tone="warn">data unavailable</Tag>
            ) : lastActive ? (
              <Tag tone={t.errors > 0 ? "bad" : "ok"}>{t.errors > 0 ? `${t.errors} errors` : "healthy"}</Tag>
            ) : (
              <Tag tone="muted">waiting for first run</Tag>
            )}
          </div>

          <div className="flex h-10 items-end gap-0.5" aria-hidden>
            {cells.map((c) => (
              <div key={c.startMs} className="flex h-full flex-1 items-end">
                <div
                  className={c.errors > 0 ? "w-full rounded-t-sm bg-status-failure" : c.spans > 0 ? "w-full rounded-t-sm bg-status-ok/80" : "h-px w-full bg-muted"}
                  style={c.spans > 0 ? { height: `${Math.max((c.spans / max) * 100, 8)}%` } : undefined}
                />
              </div>
            ))}
          </div>

          <div className="flex flex-wrap items-center gap-x-5 gap-y-1 font-mono text-xs text-muted-foreground">
            <span>
              <span className="text-foreground">{t.spans}</span> spans / 24h
            </span>
            <span>
              <span className="text-foreground">{t.activeHours}</span> active hours
            </span>
            <span>
              {lastActive ? (
                <>
                  last seen <RelativeTime iso={lastActive} />
                </>
              ) : (
                "no data yet"
              )}
            </span>
          </div>
        </CardContent>
      </Card>
    </Link>
  );
}
