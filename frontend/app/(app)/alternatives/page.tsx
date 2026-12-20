"use client";

import Link from "next/link";
import useSWR from "swr";
import {
  ArrowRight,
  Clock3,
  FlaskConical,
  GitBranch,
  Info,
  ShieldCheck,
  TrainFront,
  TriangleAlert,
} from "lucide-react";
import { api } from "@/services/api";
import type { Alternative, ConnectionAnalysis, JourneySummary } from "@/types/api";
import { cn } from "@/lib/cn";
import {
  formatDate,
  formatFreshness,
  formatSignedMinutes,
  formatTime,
} from "@/lib/format";
import { riskStyle } from "@/lib/risk";
import { SectionHeading, Card, EmptyState } from "@/components/ui/card";
import { ErrorState, PageSkeleton, Skeleton } from "@/components/ui/skeleton";
import { buttonClass } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { RiskBadge } from "@/components/risk/risk-badge";
import { DataSourceBanner } from "@/components/risk/data-source";

export default function AlternativesPage() {
  const { data, error, isLoading, mutate } = useSWR("/journeys?limit=100", () =>
    api.journeys({ limit: 100 }),
  );

  if (isLoading) return <PageSkeleton />;
  if (error || !data) {
    return (
      <ErrorState
        title="Alternatives unavailable"
        message={error instanceof Error ? error.message : "Could not load journeys."}
        onRetry={() => mutate()}
      />
    );
  }

  const risky = data.items.filter(
    (journey) => journey.worst_risk === "high_risk" || journey.worst_risk === "missed",
  );
  const safe = data.items.length - risky.length;

  return (
    <div className="space-y-6">
      <SectionHeading
        eyebrow="Recovery"
        title="Alternatives that actually exist"
        description="When a connection is at risk, Fog Mode searches onward timetables for services you could still catch. If the provider has no feasible option, it says so instead of inventing one."
        action={
          <Link href="/risk" className={buttonClass("secondary", "sm")}>
            <ShieldCheck className="h-3.5 w-3.5" /> Risk board
          </Link>
        }
      />

      <DataSourceBanner
        compact
        note="Alternatives are derived only from provider timetable data. No seat availability or real booking data is claimed."
      />

      <div className="grid gap-3 sm:grid-cols-3">
        <div className="rounded-2xl border border-ink-900/[0.08] bg-white/80 p-4">
          <p className="font-mono text-[9px] uppercase tracking-[0.16em] text-ink-400">
            Journeys needing recovery
          </p>
          <p className="mt-1 font-mono text-2xl font-semibold text-[#a33d16]">{risky.length}</p>
        </div>
        <div className="rounded-2xl border border-ink-900/[0.08] bg-white/80 p-4">
          <p className="font-mono text-[9px] uppercase tracking-[0.16em] text-ink-400">
            Journeys requiring none
          </p>
          <p className="mt-1 font-mono text-2xl font-semibold text-signal-700">{safe}</p>
        </div>
        <div className="rounded-2xl border border-ink-900/[0.08] bg-white/80 p-4">
          <p className="font-mono text-[9px] uppercase tracking-[0.16em] text-ink-400">Rules</p>
          <p className="mt-1 text-[11px] leading-relaxed text-ink-500">
            Same day, 12-hour horizon, deduplicated per train, ranked by earliest departure.
          </p>
        </div>
      </div>

      {risky.length ? (
        <div className="space-y-5">
          {risky.map((journey) => (
            <AlternativesPanel key={journey.id} journey={journey} />
          ))}
        </div>
      ) : (
        <EmptyState
          icon={<ShieldCheck className="h-5 w-5" />}
          title="No broken connections"
          description="No journey currently has a high-risk or missed connection, so no alternatives are needed. Run a demo scenario to break one intentionally."
          action={
            <Link href="/demo" className={buttonClass("primary", "sm")}>
              <FlaskConical className="h-3.5 w-3.5" /> Open demo lab
            </Link>
          }
        />
      )}
    </div>
  );
}

function AlternativesPanel({ journey }: { journey: JourneySummary }) {
  const { data, error, isLoading, mutate } = useSWR(
    `/journeys/${journey.id}/alternatives`,
    () => api.alternatives(journey.id),
  );
  const style = riskStyle(journey.worst_risk);

  return (
    <Card className="overflow-hidden">
      <div className={cn("h-1 w-full", style.bar)} />
      <div className="flex flex-wrap items-start justify-between gap-3 p-5">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <RiskBadge level={journey.worst_risk} score={journey.worst_risk_score} size="sm" />
            <span className="font-mono text-[10px] uppercase tracking-[0.12em] text-ink-400">
              {journey.route_label} · {formatDate(journey.travel_date)}
            </span>
          </div>
          <h2 className="mt-1.5 text-base font-semibold tracking-[-0.02em] text-ink-900">
            {journey.name}
          </h2>
        </div>
        <div className="flex items-center gap-2">
          <Link
            href={`/journeys/${journey.id}`}
            className="inline-flex items-center gap-1 text-[11px] font-semibold text-ink-500 hover:text-ink-900"
          >
            Journey <ArrowRight className="h-3 w-3" />
          </Link>
          <button
            type="button"
            onClick={() => mutate()}
            className="rounded-full border border-ink-900/10 bg-white px-3 py-1.5 text-[10px] font-semibold text-ink-500 hover:border-ink-900/25 hover:text-ink-900"
          >
            Recheck
          </button>
        </div>
      </div>

      {isLoading ? (
        <div className="space-y-2 px-5 pb-5">
          <Skeleton className="h-24 rounded-2xl" />
          <Skeleton className="h-16 rounded-2xl" />
        </div>
      ) : error ? (
        <div className="mx-5 mb-5 rounded-xl border border-[#f4bfcd] bg-[#fdeaef] px-4 py-3 text-xs text-[#a11d3c]">
          {error instanceof Error ? error.message : "Could not load alternatives."}
        </div>
      ) : data ? (
        <div className="space-y-4 border-t border-ink-900/[0.06] p-5">
          <p
            className={cn(
              "flex items-start gap-2 rounded-xl px-3.5 py-2.5 text-[11px] leading-relaxed",
              data.available
                ? "border border-signal-200 bg-signal-50/60 text-signal-700"
                : "border border-ink-900/10 bg-mist-100/60 text-ink-500",
            )}
          >
            {data.available ? (
              <GitBranch className="mt-0.5 h-3.5 w-3.5 shrink-0" />
            ) : (
              <Info className="mt-0.5 h-3.5 w-3.5 shrink-0" />
            )}
            {data.message}
          </p>

          {data.connections.map((connection) => (
            <ConnectionAlternatives key={connection.id} connection={connection} />
          ))}

          <p className="flex items-center gap-1.5 font-mono text-[9px] uppercase tracking-[0.12em] text-ink-300">
            <FlaskConical className="h-3 w-3" /> provider timetables · no seat availability
          </p>
        </div>
      ) : null}
    </Card>
  );
}

function ConnectionAlternatives({ connection }: { connection: ConnectionAnalysis }) {
  return (
    <div>
      <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
        <div>
          <p className="text-xs font-semibold text-ink-800">
            Transfer at {connection.interchange.name}
          </p>
          <p className="font-mono text-[10px] text-ink-400">
            {connection.from_leg_sequence} → {connection.to_leg_sequence} ·{" "}
            {connection.recommended_action}
          </p>
        </div>
        <RiskBadge level={connection.risk_level} size="sm" />
      </div>

      {connection.alternatives.length ? (
        <ol className="space-y-2">
          {connection.alternatives.map((alternative) => (
            <AlternativeCard key={alternative.id} alternative={alternative} />
          ))}
        </ol>
      ) : (
        <div className="flex items-start gap-2.5 rounded-xl border border-dashed border-ink-900/12 px-3.5 py-3">
          <TriangleAlert className="mt-0.5 h-3.5 w-3.5 shrink-0 text-[#8a5a00]" />
          <p className="text-[11px] leading-relaxed text-ink-500">
            The provider returned no feasible onward service for this connection. Fog Mode will
            not fabricate a train or seat.
          </p>
        </div>
      )}
    </div>
  );
}

function AlternativeCard({ alternative }: { alternative: Alternative }) {
  const feasible = alternative.feasibility === "feasible";
  return (
    <li
      className={cn(
        "flex flex-wrap items-center gap-3 rounded-2xl border px-3.5 py-3",
        feasible
          ? "border-signal-200 bg-signal-50/50"
          : "border-[#f0d69b] bg-amber-mist/40",
      )}
    >
      <span
        className={cn(
          "flex h-9 w-9 shrink-0 items-center justify-center rounded-xl font-mono text-[11px] font-semibold",
          feasible ? "bg-white text-signal-700" : "bg-white text-[#8a5a00]",
        )}
      >
        #{alternative.rank}
      </span>
      <div className="min-w-0 flex-1">
        <div className="flex flex-wrap items-center gap-2">
          <p className="text-xs font-semibold text-ink-900">
            {alternative.train.number} · {alternative.train.name}
          </p>
          <Badge tone={feasible ? "signal" : "amber"} className="px-2 py-0">
            {alternative.feasibility}
          </Badge>
          {alternative.data_basis ? (
            <Badge
              tone={alternative.data_basis === "fresh_running" ? "signal" : "outline"}
              className="px-2 py-0"
            >
              {alternative.data_basis === "fresh_running"
                ? alternative.is_live
                  ? "live running status"
                  : "current running status (simulated)"
                : "timetable only"}
            </Badge>
          ) : null}
        </div>
        <p className="mt-0.5 flex flex-wrap items-center gap-x-2 font-mono text-[10px] text-ink-500">
          <TrainFront className="h-3 w-3 text-ink-300" />
          {formatDate(alternative.scheduled_departure)} · {alternative.from_station.code} {formatTime(alternative.scheduled_departure)}
          <span className="text-ink-300">→</span>
          {alternative.to_station.code} {formatTime(alternative.scheduled_arrival)}
          <span className="text-ink-300">·</span>
          {formatDate(alternative.scheduled_arrival)}
        </p>
        {alternative.personalised_required_minutes != null ? (
          <p className="mt-1 font-mono text-[10px] text-ink-500">
            personalised requirement:{" "}
            {alternative.walking_requirement_minutes ?? "—"} walk +{" "}
            {alternative.boarding_allowance_minutes ?? "—"} boarding +{" "}
            {alternative.safety_buffer_minutes ?? "—"} safety ={" "}
            {alternative.personalised_required_minutes} min · ticket availability not checked
          </p>
        ) : null}
        <p className="mt-1 text-[10px] leading-relaxed text-ink-400">{alternative.reason}</p>
      </div>
      <div className="text-right">
        <p
          className={cn(
            "font-mono text-sm font-semibold tabular-nums",
            feasible ? "text-signal-700" : "text-amber-ink",
          )}
        >
          {alternative.transfer_buffer_minutes !== null
            ? formatSignedMinutes(alternative.transfer_buffer_minutes)
            : "unknown"}
        </p>
        <p className="font-mono text-[9px] uppercase tracking-[0.1em] text-ink-400">buffer</p>
        <p className="mt-1 flex items-center justify-end gap-1 font-mono text-[9px] text-ink-300">
          <Clock3 className="h-2.5 w-2.5" />
          {formatFreshness(alternative.data_freshness_seconds)}
        </p>
      </div>
    </li>
  );
}
