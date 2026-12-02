"use client";

import { useState } from "react";
import { Loader2, ShieldCheck } from "lucide-react";

import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Tag } from "@/components/ui/tag";
import type { RegressionCaseRef } from "@/lib/api";

type Busy = "idle" | "creating" | "activating";

async function call<T>(url: string, method: "POST" | "PATCH", body: unknown): Promise<T> {
  const res = await fetch(url, {
    method,
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  const data = await res.json().catch(() => null);
  if (!res.ok) throw new Error((data && data.detail) || `request failed (${res.status})`);
  return data as T;
}

/** Promote this failure to a regression case, then activate it so the CI gate enforces it. */
export function PromoteCaseCard({ runId }: { runId: string }) {
  const [entrypoint, setEntrypoint] = useState("");
  const [priority, setPriority] = useState("P1");
  const [busy, setBusy] = useState<Busy>("idle");
  const [error, setError] = useState<string | null>(null);
  const [created, setCreated] = useState<RegressionCaseRef | null>(null);

  async function create() {
    const trimmed = entrypoint.trim();
    if (!trimmed || busy !== "idle") return;
    setBusy("creating");
    setError(null);
    try {
      setCreated(
        await call<RegressionCaseRef>(`/api/runs/${encodeURIComponent(runId)}/regression-case`, "POST", {
          entrypoint: trimmed,
          priority,
        })
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "unknown error");
    } finally {
      setBusy("idle");
    }
  }

  async function activate() {
    if (!created || busy !== "idle") return;
    setBusy("activating");
    setError(null);
    try {
      setCreated(
        await call<RegressionCaseRef>(`/api/regression-cases/${encodeURIComponent(created.id)}`, "PATCH", {
          status: "active",
        })
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "unknown error");
    } finally {
      setBusy("idle");
    }
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2">
          <ShieldCheck className="size-4 text-muted-foreground" />
          Gate pull requests
          {created && <Tag tone={created.status === "active" ? "ok" : "warn"}>{created.status}</Tag>}
        </CardTitle>
      </CardHeader>
      <CardContent className="flex flex-col gap-3">
        <p className="text-sm text-muted-foreground">
          Register this failure as a regression case. New cases start as <code className="font-mono">proposed</code> and
          never block a PR until you activate them; the CI gate then replays the case on every pull request.
        </p>

        {!created && (
          <div className="flex flex-wrap items-center gap-2">
            <input
              type="text"
              value={entrypoint}
              onChange={(e) => setEntrypoint(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter") create();
              }}
              placeholder="myagent.main:run"
              aria-label="Agent entrypoint"
              disabled={busy !== "idle"}
              className="h-8 min-w-0 flex-1 rounded-lg border border-border bg-background px-2.5 font-mono text-sm text-foreground outline-none placeholder:text-muted-foreground focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/50 disabled:opacity-50 sm:min-w-64"
            />
            <select
              value={priority}
              onChange={(e) => setPriority(e.target.value)}
              aria-label="Priority"
              disabled={busy !== "idle"}
              className="h-8 rounded-lg border border-border bg-background px-2 text-sm text-foreground disabled:opacity-50"
            >
              <option value="P0">P0 blocks on any failure</option>
              <option value="P1">P1</option>
              <option value="P2">P2</option>
            </select>
            <Button onClick={create} disabled={busy !== "idle" || !entrypoint.trim()}>
              {busy === "creating" ? (
                <Loader2 data-icon="inline-start" className="animate-spin" />
              ) : (
                <ShieldCheck data-icon="inline-start" />
              )}
              Register case
            </Button>
          </div>
        )}

        {created && (
          <div className="flex flex-col gap-2">
            <p className="text-sm text-foreground">
              {created.title} <span className="font-mono text-xs text-muted-foreground">({created.priority} · {created.id})</span>
            </p>
            {created.status === "proposed" ? (
              <div className="flex items-center gap-2">
                <Button onClick={activate} disabled={busy !== "idle"}>
                  {busy === "activating" && <Loader2 data-icon="inline-start" className="animate-spin" />}
                  Activate: block PRs on this case
                </Button>
                <span className="text-xs text-muted-foreground">Review the generated test above first.</span>
              </div>
            ) : (
              <p className="text-sm text-muted-foreground">
                Active: <code className="font-mono">agentreplay ci gate</code> now replays this case on every PR.
              </p>
            )}
          </div>
        )}

        {error && (
          <div className="rounded-sm border border-status-failure/40 bg-status-failure/10 px-2.5 py-1.5 font-mono text-xs text-status-failure">
            {error}
          </div>
        )}
      </CardContent>
    </Card>
  );
}
