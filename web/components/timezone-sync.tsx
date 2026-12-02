"use client";

import { useEffect } from "react";
import { useRouter } from "next/navigation";

import { TZ_COOKIE } from "@/lib/activity";

/**
 * Hours are bucketed on the viewer's local clock, which only the browser knows.
 * Stores its UTC offset in a cookie the server pages read, and refreshes once if it changed.
 */
export function TimezoneSync({ current }: { current: number }) {
  const router = useRouter();

  useEffect(() => {
    const offset = -new Date().getTimezoneOffset();
    if (offset === current) return;
    document.cookie = `${TZ_COOKIE}=${offset}; path=/; max-age=31536000; samesite=lax`;
    router.refresh();
  }, [current, router]);

  return null;
}
