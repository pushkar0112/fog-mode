import Link from "next/link";
import { ArrowRight, Clock3, GitBranch, TrainFront } from "lucide-react";
import type { JourneySummary } from "@/types/api";
import { formatDate, formatTime } from "@/lib/format";
import { riskStyle } from "@/lib/risk";
import { journeyDelayLabel } from "@/lib/train";
import { cn } from "@/lib/cn";
import { RiskBadge } from "@/components/risk/risk-badge";

export function JourneyCard({
  journey,
  className,
  compact = false,
}: {
  journey: JourneySummary;
  className?: string;
  compact?: boolean;
}) {
  const style = riskStyle(journey.worst_risk);
  const delayLabel = journeyDelayLabel(journey);
  const delayed = (journey.delay_minutes ?? 0) > 0;
  return (
    <Link
      href={`/journeys/${journey.id}`}
      className={cn(
        "group relative block overflow-hidden rounded-[1.35rem] border border-ink-900/[0.08] bg-white/90 p-5 transition-all duration-300 hover:-translate-y-0.5 hover:border-ink-900/20 hover:shadow-[0_26px_60px_-38px_rgba(6,21,18,0.55)]",
        className,
      )}
    >
      <span className={cn("absolute inset-y-0 left-0 w-[3px]", style.bar)} aria-hidden />
      <div className="flex items-start justify-between gap-4">
        <div className="min-w-0">
          <p className="font-mono text-[10px] uppercase tracking-[0.16em] text-ink-400">
            {journey.route_label} · {formatDate(journey.travel_date)}
          </p>
          <h3 className="mt-1 truncate text-[15px] font-semibold tracking-[-0.02em] text-ink-900">
            {journey.name}
          </h3>
        </div>
        <RiskBadge level={journey.worst_risk} size="sm" />
      </div>

      <div className="mt-4 flex items-end justify-between gap-4">
        <div className="flex items-center gap-2.5">
          <span className="font-mono text-2xl font-semibold tabular-nums tracking-[-0.04em] text-ink-900">
            {formatTime(journey.departure_time)}
          </span>
          <span className="pb-1 font-mono text-[10px] text-ink-300">→</span>
          <span className="font-mono text-2xl font-semibold tabular-nums tracking-[-0.04em] text-ink-500">
            {formatTime(journey.arrival_time)}
          </span>
        </div>
        <span className="inline-flex items-center gap-1 pb-1 text-[11px] font-medium text-ink-400 transition-colors group-hover:text-signal-700">
          Details <ArrowRight className="h-3.5 w-3.5" />
        </span>
      </div>

      {!compact ? (
        <>
          <div className="mt-4 flex flex-wrap items-center gap-x-4 gap-y-2 border-t border-ink-900/[0.06] pt-3.5 font-mono text-[10px] text-ink-400">
            <span className="inline-flex items-center gap-1.5">
              <TrainFront className="h-3 w-3" />
              {journey.leg_count} train{journey.leg_count === 1 ? "" : "s"}
            </span>
            <span className="inline-flex items-center gap-1.5">
              <GitBranch className="h-3 w-3" />
              {journey.connection_count} connection{journey.connection_count === 1 ? "" : "s"}
            </span>
            <span
              className={cn(
                "inline-flex items-center gap-1.5",
                delayed ? "font-semibold text-[#8a5a00]" : "",
              )}
            >
              <Clock3 className="h-3 w-3" />
              {delayLabel}
            </span>
            <span className="ml-auto flex items-center gap-1.5">
              {journey.monitoring_state && journey.monitoring_state !== "not_monitored" ? (
                <span className="rounded-full bg-signal-50 px-2 py-0.5 uppercase tracking-[0.1em] text-signal-700">
                  monitoring {journey.monitoring_state.replace("_", " ")}
                </span>
              ) : null}
              <span className="rounded-full bg-mist-100 px-2 py-0.5 uppercase tracking-[0.1em]">
                {journey.status}
              </span>
            </span>
          </div>
          {journey.legs.length > 0 ? (
            <div className="mt-3 flex flex-wrap items-center gap-1.5">
              {journey.legs.map((leg, index) => (
                <span key={leg.id} className="flex items-center gap-1.5">
                  <span className="rounded-md border border-ink-900/[0.08] bg-mist-50 px-1.5 py-0.5 font-mono text-[9px] text-ink-500">
                    {leg.train.number}
                  </span>
                  {index < journey.legs.length - 1 ? (
                    <span className="text-[8px] text-ink-300">····</span>
                  ) : null}
                </span>
              ))}
            </div>
          ) : null}
        </>
      ) : null}
    </Link>
  );
}
