import { NextResponse } from "next/server";

import { IngestApiError, patchRegressionCaseStatus } from "@/lib/api";
import { projectScopeOrNull } from "@/lib/viewer";

// Statuses a user may move a case to from the viewer. Ingest still enforces which transitions are legal.
const SETTABLE = new Set(["active", "muted"]);

export async function PATCH(request: Request, ctx: RouteContext<"/api/regression-cases/[caseId]">) {
  const { caseId } = await ctx.params;

  const scope = await projectScopeOrNull();
  if (!scope) {
    return NextResponse.json({ detail: "not signed in or no project selected" }, { status: 401 });
  }

  let status: unknown;
  try {
    status = (await request.json())?.status;
  } catch {
    return NextResponse.json({ detail: "invalid JSON body" }, { status: 400 });
  }
  if (typeof status !== "string" || !SETTABLE.has(status)) {
    return NextResponse.json({ detail: "status must be active or muted" }, { status: 400 });
  }

  try {
    return NextResponse.json(await patchRegressionCaseStatus(scope, caseId, status));
  } catch (err) {
    if (err instanceof IngestApiError) {
      return NextResponse.json({ detail: err.message }, { status: err.status });
    }
    return NextResponse.json({ detail: err instanceof Error ? err.message : "unknown error" }, { status: 500 });
  }
}
