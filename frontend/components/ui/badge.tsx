import type { HTMLAttributes } from "react";
import { cn } from "@/lib/cn";

type Tone = "neutral" | "signal" | "amber" | "critical" | "outline" | "dark";

const tones: Record<Tone, string> = {
  neutral: "bg-mist-100 text-ink-600 border-transparent",
  signal: "bg-signal-50 text-signal-700 border-signal-200",
  amber: "bg-amber-mist text-amber-ink border-[#f0d69b]",
  critical: "bg-[#fdeaef] text-[#a11d3c] border-[#f4bfcd]",
  outline: "bg-transparent text-ink-500 border-ink-900/15",
  dark: "bg-ink-900 text-mist-50 border-transparent",
};

export function Badge({
  tone = "neutral",
  className,
  children,
  ...props
}: HTMLAttributes<HTMLSpanElement> & { tone?: Tone }) {
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 font-mono text-[10px] font-medium uppercase tracking-[0.12em]",
        tones[tone],
        className,
      )}
      {...props}
    >
      {children}
    </span>
  );
}
