import type { RiskLevel } from "@/types/api";
import { riskStyle } from "@/lib/risk";
import { cn } from "@/lib/cn";

export function RiskBadge({
  level,
  score,
  size = "md",
  withDot = true,
  className,
}: {
  level: RiskLevel | string;
  score?: number | null;
  size?: "sm" | "md" | "lg";
  withDot?: boolean;
  className?: string;
}) {
  const style = riskStyle(level);
  return (
    <span
      className={cn(
        "inline-flex shrink-0 items-center gap-1.5 rounded-full border font-semibold tracking-[-0.01em]",
        style.bg,
        style.border,
        style.text,
        size === "sm" && "px-2.5 py-0.5 text-[11px]",
        size === "md" && "px-3 py-1 text-xs",
        size === "lg" && "px-4 py-1.5 text-sm",
        className,
      )}
    >
      {withDot ? <span className={cn("h-1.5 w-1.5 rounded-full", style.dot)} aria-hidden /> : null}
      {style.label}
      {score !== undefined && score !== null ? (
        <span className="font-mono text-[10px] font-medium opacity-60">{score}</span>
      ) : null}
    </span>
  );
}

export function RiskDot({ level, className }: { level: RiskLevel | string; className?: string }) {
  const style = riskStyle(level);
  return (
    <span
      title={style.label}
      className={cn("inline-block h-2 w-2 rounded-full", style.dot, className)}
      aria-label={style.label}
    />
  );
}
