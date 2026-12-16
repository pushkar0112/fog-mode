"use client";

import { useEffect, useState } from "react";
import { formatFreshness } from "@/lib/format";

/**
 * Renders a relative freshness label without calling Date.now() during render.
 * The clock is read asynchronously after mount, keeping render pure.
 */
export function FreshnessFrom({
  timestamp,
  fallback = "—",
}: {
  timestamp: string | null | undefined;
  fallback?: string;
}) {
  const [now, setNow] = useState<number | null>(null);

  useEffect(() => {
    if (!timestamp) return;
    const tick = () => setNow(Date.now());
    const timeout = window.setTimeout(tick, 30);
    const interval = window.setInterval(tick, 60_000);
    return () => {
      window.clearTimeout(timeout);
      window.clearInterval(interval);
    };
  }, [timestamp]);

  if (!timestamp) return <>{fallback}</>;
  if (now === null) return <span className="opacity-60">recently</span>;
  return <>{formatFreshness((now - new Date(timestamp).getTime()) / 1000)}</>;
}
