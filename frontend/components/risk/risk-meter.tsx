import { riskStyle } from "@/lib/risk";
import type { RiskLevel } from "@/types/api";
import { cn } from "@/lib/cn";

export function RiskMeter({
  level,
  score,
  label = "Connection risk",
  compact = false,
}: {
  level: RiskLevel | string;
  score: number;
  label?: string;
  compact?: boolean;
}) {
  const style = riskStyle(level);
  return (
    <div>
      <div className="flex items-baseline justify-between gap-3">
        <span className="text-[10px] font-semibold uppercase tracking-[0.14em] text-ink-400">
          {label}
        </span>
        <span className={cn("font-mono text-sm font-semibold tabular-nums", style.text)}>
          {Math.round(score)}
          <span className="text-[10px] font-normal opacity-60"> / 100</span>
        </span>
      </div>
      <div
        className={cn("mt-1.5 overflow-hidden rounded-full bg-ink-900/[0.07]", compact ? "h-1.5" : "h-2")}
        role="meter"
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={Math.round(score)}
        aria-label={`${label}: ${style.label}`}
      >
        <div
          className={cn("h-full rounded-full transition-[width] duration-500", style.bar)}
          style={{ width: `${Math.max(4, Math.min(100, score))}%` }}
        />
      </div>
    </div>
  );
}

export function BufferBar({
  available,
  required,
  buffer,
}: {
  available: number | null;
  required: number | null;
  buffer: number | null;
}) {
  const max = Math.max(available ?? 0, required ?? 0, 1);
  const availableWidth = Math.min(100, ((available ?? 0) / max) * 100);
  const requiredWidth = Math.min(100, ((required ?? 0) / max) * 100);
  return (
    <div className="space-y-2">
      <div className="relative h-2.5 overflow-hidden rounded-full bg-mist-200">
        <div
          className="absolute inset-y-0 left-0 rounded-full bg-signal-300"
          style={{ width: `${availableWidth}%` }}
        />
        <div
          className="absolute inset-y-0 left-0 rounded-full border-r-2 border-ink-800/50 bg-ink-900/15"
          style={{ width: `${requiredWidth}%` }}
        />
      </div>
      <div className="flex flex-wrap items-center gap-x-4 gap-y-1 font-mono text-[10px] text-ink-400">
        <span className="inline-flex items-center gap-1.5">
          <span className="h-1.5 w-3 rounded-full bg-signal-300" /> {available ?? "?"} min usable
        </span>
        <span className="inline-flex items-center gap-1.5">
          <span className="h-1.5 w-3 rounded-full bg-ink-900/20" /> {required ?? "?"} min required
        </span>
        {buffer !== null ? (
          <span className={buffer < 0 ? "font-semibold text-[#b02446]" : "font-semibold text-signal-700"}>
            {buffer > 0 ? "+" : ""}
            {Math.round(buffer)} min remaining
          </span>
        ) : null}
      </div>
    </div>
  );
}
