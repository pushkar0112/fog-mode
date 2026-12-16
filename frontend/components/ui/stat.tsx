import type { ReactNode } from "react";
import { cn } from "@/lib/cn";

export function StatTile({
  label,
  value,
  hint,
  icon,
  tone = "default",
  className,
}: {
  label: string;
  value: ReactNode;
  hint?: ReactNode;
  icon?: ReactNode;
  tone?: "default" | "signal" | "warning" | "critical" | "muted";
  className?: string;
}) {
  return (
    <div
      className={cn(
        "rounded-[1.35rem] border border-ink-900/[0.08] bg-white/90 p-5",
        className,
      )}
    >
      <div className="flex items-start justify-between gap-3">
        <p className="font-mono text-[10px] font-medium uppercase tracking-[0.16em] text-ink-400">
          {label}
        </p>
        {icon ? (
          <span
            className={cn(
              "flex h-7 w-7 items-center justify-center rounded-lg",
              tone === "default" && "bg-mist-100 text-ink-500",
              tone === "signal" && "bg-signal-50 text-signal-600",
              tone === "warning" && "bg-amber-mist text-[#8a5a00]",
              tone === "critical" && "bg-[#fdeaef] text-[#b02446]",
              tone === "muted" && "bg-mist-100 text-ink-300",
            )}
          >
            {icon}
          </span>
        ) : null}
      </div>
      <p
        className={cn(
          "mt-2 font-mono text-[28px] font-semibold leading-none tabular-nums tracking-[-0.05em]",
          tone === "default" && "text-ink-900",
          tone === "signal" && "text-signal-700",
          tone === "warning" && "text-amber-ink",
          tone === "critical" && "text-[#b02446]",
          tone === "muted" && "text-ink-400",
        )}
      >
        {value}
      </p>
      {hint ? <p className="mt-2 text-xs leading-relaxed text-ink-400">{hint}</p> : null}
    </div>
  );
}

export function MetricPair({
  left,
  right,
  leftLabel,
  rightLabel,
}: {
  left: ReactNode;
  right: ReactNode;
  leftLabel: string;
  rightLabel: string;
}) {
  return (
    <div className="grid grid-cols-2 gap-4">
      <div>
        <p className="font-mono text-[9px] uppercase tracking-[0.14em] text-ink-400">{leftLabel}</p>
        <p className="mt-0.5 text-sm font-semibold text-ink-900">{left}</p>
      </div>
      <div>
        <p className="font-mono text-[9px] uppercase tracking-[0.14em] text-ink-400">{rightLabel}</p>
        <p className="mt-0.5 text-sm font-semibold text-ink-900">{right}</p>
      </div>
    </div>
  );
}
