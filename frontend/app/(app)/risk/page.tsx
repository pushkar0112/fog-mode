"use client";

import { useMemo, useState } from "react";
import Link from "next/link";
import useSWR from "swr";
import {
  ArrowRight,
  FlaskConical,
  GitBranch,
  RefreshCw,
  ShieldAlert,
  ShieldCheck,
  SlidersHorizontal,
  TriangleAlert,
} from "lucide-react";
import { api } from "@/services/api";
import type { JourneySummary } from "@/types/api";
import { cn } from "@/lib/cn";
import { formatDate } from "@/lib/format";
import { riskRank, riskStyle, RISK_STYLES } from "@/lib/risk";
import { dataSourceProviderLabel, journeyDelayLabel, legsDataSource } from "@/lib/train";
import { SectionHeading, Card, EmptyState } from "@/components/ui/card";
import { ErrorState, PageSkeleton, Skeleton } from "@/components/ui/skeleton";
import { FreshnessFrom } from "@/components/ui/relative-time";
import { Button, buttonClass } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { RiskBadge } from "@/components/risk/risk-badge";
import { RiskMeter } from "@/components/risk/risk-meter";
import { DataSourceBanner } from "@/components/risk/data-source";
import { ConnectionCard } from "@/components/risk/connection-card";

export default function RiskBoardPage() {
  const { data, error, isLoading, mutate } = useSWR("/journeys?limit=100", () =>
    api.journeys({ limit: 100 }),
  );
  const [selected, setSelected] = useState<string | null>(null);

  const journeys = useMemo(
    () =>
      [...(data?.items ?? [])].sort((a, b) => {
        const risk = riskRank(a.worst_risk) - riskRank(b.worst_risk);
        if (risk !== 0) return risk;
        return a.travel_date.localeCompare(b.travel_date);
      }),
    [data],
  );

  const riskiest = journeys[0];
  const activeId = selected ?? riskiest?.id ?? null;
  const activeJourney = journeys.find((journey) => journey.id === activeId) ?? riskiest;

  const {
    data: risk,
    error: riskError,
    isLoading: riskLoading,
    mutate: mutateRisk,
  } = useSWR(activeId ? `/journeys/${activeId}/risk` : null, () => api.journeyRisk(activeId!));

  if (isLoading) return <PageSkeleton />;
  if (error || !data) {
    return (
      <ErrorState
        title="Risk board unavailable"
        message={error instanceof Error ? error.message : "Could not load journeys."}
        onRetry={() => mutate()}
      />
    );
  }

  const counts = journeys.reduce(
    (acc, journey) => {
      acc[journey.worst_risk] = (acc[journey.worst_risk] ?? 0) + 1;
      return acc;
    },
    {} as Record<string, number>,
  );
  const alerting = journeys.filter((journey) =>
    ["caution", "high_risk", "missed", "unknown"].includes(journey.worst_risk),
  );
  const selectedSource =
    risk?.data_source ??
    (activeJourney ? legsDataSource(activeJourney.legs) : "simulated");
  const selectedLive = risk?.is_live ?? selectedSource === "live";
  const riskKind = risk?.is_live
    ? "live"
    : risk?.simulated
      ? "simulated"
      : risk
        ? "mixed"
        : selectedSource === "live"
          ? "live"
          : selectedSource === "simulated"
            ? "simulated"
            : "mixed";

  return (
    <div className="space-y-6">
      <SectionHeading
        eyebrow="Risk board"
        title="Every connection, one verdict"
        description="A severity-ordered view of all itineraries with the arithmetic, evidence and recommended action behind each score."
        action={
          <>
            <Button
              variant="secondary"
              size="sm"
              onClick={() => {
                mutate();
                mutateRisk();
              }}
              icon={<RefreshCw className="h-3.5 w-3.5" />}
            >
              Recheck
            </Button>
            <Link href="/alternatives" className={buttonClass("primary", "sm")}>
              <GitBranch className="h-3.5 w-3.5" /> Alternatives
            </Link>
          </>
        }
      />

      <DataSourceBanner compact isLive={selectedLive} source={selectedSource} />

      <div className="grid grid-cols-2 gap-3 sm:grid-cols-5">
        {(["missed", "high_risk", "caution", "unknown", "safe"] as const).map((level) => (
          <div
            key={level}
            className={cn("rounded-2xl border p-4", RISK_STYLES[level].bg, RISK_STYLES[level].border)}
          >
            <div className="flex items-center justify-between">
              <p
                className={cn(
                  "font-mono text-[9px] uppercase tracking-[0.14em]",
                  RISK_STYLES[level].text,
                )}
              >
                {RISK_STYLES[level].short}
              </p>
              <span className={cn("h-1.5 w-1.5 rounded-full", RISK_STYLES[level].dot)} />
            </div>
            <p className={cn("mt-2 font-mono text-2xl font-semibold tabular-nums", RISK_STYLES[level].text)}>
              {counts[level] ?? 0}
            </p>
            <p className="mt-0.5 text-[10px] opacity-60">journeys</p>
          </div>
        ))}
      </div>

      {journeys.length === 0 ? (
        <EmptyState
          icon={<ShieldCheck className="h-5 w-5" />}
          title="Nothing to assess yet"
          description="Create a journey or load the demo scenarios to populate the risk board."
          action={
            <Link href="/demo" className={buttonClass("primary", "sm")}>
              <FlaskConical className="h-3.5 w-3.5" /> Open demo lab
            </Link>
          }
        />
      ) : (
        <div className="grid gap-5 xl:grid-cols-[320px_1fr]">
          <div className="space-y-2">
            <div className="flex items-center justify-between px-1">
              <p className="font-mono text-[10px] uppercase tracking-[0.16em] text-ink-400">
                Journeys by severity
              </p>
              <Badge tone="outline">{journeys.length}</Badge>
            </div>
            <div className="max-h-[720px] space-y-1.5 overflow-y-auto pr-1 scrollbar-thin">
              {journeys.map((journey) => (
                <JourneyRiskRow
                  key={journey.id}
                  journey={journey}
                  selected={journey.id === activeId}
                  onSelect={() => setSelected(journey.id)}
                />
              ))}
            </div>

            <Card className="mt-4 p-4">
              <p className="flex items-center gap-2 text-[11px] font-semibold text-ink-800">
                <SlidersHorizontal className="h-3.5 w-3.5 text-ink-400" /> Thresholds
              </p>
              <dl className="mt-2.5 space-y-1.5 font-mono text-[10px]">
                <div className="flex justify-between text-ink-400">
                  <dt>Caution below</dt>
                  <dd className="text-ink-700">{risk?.connections[0]?.thresholds.caution_buffer_minutes ?? 20} min</dd>
                </div>
                <div className="flex justify-between text-ink-400">
                  <dt>High risk below</dt>
                  <dd className="text-ink-700">{risk?.connections[0]?.thresholds.high_risk_buffer_minutes ?? 5} min</dd>
                </div>
                <div className="flex justify-between text-ink-400">
                  <dt>Boarding cutoff</dt>
                  <dd className="text-ink-700">{risk?.connections[0]?.boarding_cutoff_minutes ?? 10} min</dd>
                </div>
                <div className="flex justify-between text-ink-400">
                  <dt>Stale after</dt>
                  <dd className="text-ink-700">
                    {risk?.connections[0]?.breakdown?.data?.stale_data_seconds
                      ? `${Math.round(
                          (risk.connections[0].breakdown.data!.stale_data_seconds as number) / 60,
                        )} min`
                      : "15 min"}
                  </dd>
                </div>
              </dl>
              <p className="mt-2.5 text-[10px] leading-relaxed text-ink-400">
                Thresholds are configured on the backend. Unknown inputs are never treated as
                zero.
              </p>
            </Card>
          </div>

          <div className="min-w-0 space-y-4">
            {activeJourney ? (
              <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-ink-900/[0.08] bg-white/80 px-4 py-3">
                <div>
                  <p className="text-sm font-semibold text-ink-900">{activeJourney.name}</p>
                  <p className="mt-0.5 font-mono text-[10px] text-ink-400">
                    {activeJourney.route_label} · {formatDate(activeJourney.travel_date)} ·{" "}
                    {activeJourney.leg_count} trains
                  </p>
                </div>
                <div className="flex items-center gap-2">
                  <RiskBadge level={activeJourney.worst_risk} score={activeJourney.worst_risk_score} />
                  <Link
                    href={`/journeys/${activeJourney.id}/risk`}
                    className="inline-flex items-center gap-1 text-[11px] font-semibold text-signal-700 hover:text-signal-600"
                  >
                    Focus view <ArrowRight className="h-3 w-3" />
                  </Link>
                </div>
              </div>
            ) : null}

            {riskLoading ? (
              <div className="space-y-3">
                <Skeleton className="h-40 rounded-[1.35rem]" />
                <Skeleton className="h-56 rounded-[1.35rem]" />
              </div>
            ) : riskError ? (
              <ErrorState
                title="Analysis unavailable"
                message={riskError instanceof Error ? riskError.message : "Could not load risk."}
                onRetry={() => mutateRisk()}
              />
            ) : risk ? (
              <>
                <Card className="p-5 sm:p-6">
                  <div className="flex flex-wrap items-start justify-between gap-4">
                    <div className="max-w-lg">
                      <p className="font-mono text-[10px] uppercase tracking-[0.16em] text-ink-400">
                        Overall recommendation
                      </p>
                      <p className="mt-2 text-sm leading-relaxed text-ink-700">
                        {risk.overall_recommendation}
                      </p>
                    </div>
                    <RiskBadge level={risk.worst_risk} score={risk.worst_risk_score} size="lg" />
                  </div>
                  <div className="mt-5">
                    <RiskMeter level={risk.worst_risk} score={risk.worst_risk_score} />
                  </div>
                  <div className="mt-4 flex flex-wrap items-center gap-x-5 gap-y-2 border-t border-ink-900/[0.06] pt-3.5 font-mono text-[10px] text-ink-400">
                    <span>{risk.connections.length} connection(s)</span>
                    <span>
                      analyzed <FreshnessFrom timestamp={risk.generated_at} />
                    </span>
                    <span>{dataSourceProviderLabel(riskKind)}</span>
                    {alerting.length ? (
                      <span className="text-[#8a5a00]">{alerting.length} journeys need attention</span>
                    ) : null}
                  </div>
                </Card>

                {risk.connections.length ? (
                  <div className="space-y-3">
                    {risk.connections.map((connection) => (
                      <ConnectionCard
                        key={connection.id}
                        analysis={connection}
                        journeyId={risk.journey_id}
                      />
                    ))}
                  </div>
                ) : (
                  <EmptyState
                    icon={<ShieldCheck className="h-5 w-5" />}
                    title="No transfers to score"
                    description="This is a direct itinerary. The risk engine only evaluates transfer points, and this journey has none."
                  />
                )}

                {risk.worst_risk === "high_risk" || risk.worst_risk === "missed" ? (
                  <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-[#f5c9b5] bg-[#fdeee6]/70 px-4 py-3.5">
                    <p className="flex items-center gap-2 text-xs text-[#a33d16]">
                      <TriangleAlert className="h-4 w-4 shrink-0" />
                      This connection is at risk. Feasible provider alternatives are available.
                    </p>
                    <Link href="/alternatives" className={buttonClass("secondary", "sm")}>
                      Review alternatives <ArrowRight className="h-3.5 w-3.5" />
                    </Link>
                  </div>
                ) : null}
              </>
            ) : null}
          </div>
        </div>
      )}

      <div className="flex items-start gap-2.5 rounded-2xl border border-ink-900/[0.08] bg-white/60 px-4 py-3">
        <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0 text-ink-400" />
        <p className="text-[11px] leading-relaxed text-ink-400">
          Risk scores increase from 0 to 100 as the remaining buffer shrinks. A missed connection
          scores 100; an unverified connection scores 50 because the evidence is inconclusive,
          not because it is safe.
        </p>
      </div>
    </div>
  );
}

function JourneyRiskRow({
  journey,
  selected,
  onSelect,
}: {
  journey: JourneySummary;
  selected: boolean;
  onSelect: () => void;
}) {
  const style = riskStyle(journey.worst_risk);
  const delayLabel = journeyDelayLabel(journey);
  return (
    <button
      type="button"
      onClick={onSelect}
      aria-pressed={selected}
      className={cn(
        "w-full rounded-xl border p-3 text-left transition-all",
        selected
          ? "border-ink-900/20 bg-white shadow-[0_12px_30px_-24px_rgba(6,21,18,0.6)]"
          : "border-transparent bg-white/50 hover:border-ink-900/10 hover:bg-white",
      )}
    >
      <div className="flex items-center justify-between gap-2">
        <p className="truncate text-[12px] font-semibold text-ink-900">{journey.name}</p>
        <span className={cn("h-2 w-2 shrink-0 rounded-full", style.dot)} />
      </div>
      <div className="mt-1 flex items-center justify-between gap-2 font-mono text-[9px] text-ink-400">
        <span className="truncate">
          {formatDate(journey.travel_date)} · {journey.connection_count} conn.
        </span>
        <span className={(journey.delay_minutes ?? 0) > 0 ? "text-[#8a5a00]" : ""}>
          {delayLabel}
        </span>
      </div>
      <div className="mt-1.5 flex items-center gap-1.5">
        <span className={cn("text-[10px] font-semibold", style.text)}>{style.label}</span>
        <span className="font-mono text-[9px] text-ink-300">{journey.worst_risk_score}/100</span>
      </div>
    </button>
  );
}
