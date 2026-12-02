import { NextResponse } from "next/server";

import { IngestApiError, postRegressionCase } from "@/lib/api";
import { projectScopeOrNull } from "@/lib/viewer";

const PRIORITIES = new Set(["P0", "P1", "P2"]);

export async function POST(request: Request, ctx: RouteContext<"/api/runs/[id]/regression-case">) {
  const { id } = await ctx.params;

  const scope = await projectScopeOrNull();
  if (!scope) {
    return NextResponse.json({ detail: "not signed in or no project selected" }, { status: 401 });
  }

  let entrypoint: unknown;
  let priority: unknown;
  try {
    const body = await request.json();
    entrypoint = body?.entrypoint;
    priority = body?.priority ?? "P1";
  } catch {
    return NextResponse.json({ detail: "invalid JSON body" }, { status: 400 });
  }
  if (typeof entrypoint !== "string" || entrypoint.trim() === "") {
    return NextResponse.json({ detail: "entrypoint is required" }, { status: 400 });
  }
  if (typeof priority !== "string" || !PRIORITIES.has(priority)) {
    return NextResponse.json({ detail: "priority must be P0, P1 or P2" }, { status: 400 });
  }

  try {
    return NextResponse.json(await postRegressionCase(scope, id, entrypoint.trim(), priority));
  } catch (err) {
    if (err instanceof IngestApiError) {
      return NextResponse.json({ detail: err.message }, { status: err.status });
    }
    return NextResponse.json({ detail: err instanceof Error ? err.message : "unknown error" }, { status: 500 });
  }
}
