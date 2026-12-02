"use client";

import { useEffect } from "react";

import { selectProjectAction } from "@/app/actions";

/** Opening an agent's dashboard makes it the active project, so run links and the header agree with it. */
export function RememberProject({ projectId }: { projectId: string }) {
  useEffect(() => {
    void selectProjectAction(projectId);
  }, [projectId]);
  return null;
}
