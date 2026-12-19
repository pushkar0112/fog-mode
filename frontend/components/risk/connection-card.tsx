"use client";

import { useState } from "react";
import Link from "next/link";
import {
  AlertTriangle,
  ArrowRight,
  ChevronDown,
  Clock3,
  GitBranch,
  Info,
  ShieldCheck,
  TrainFront,
} from "lucide-react";
import type { ConnectionAnalysis } from "@/types/api";
import { cn } from "@/lib/cn";
import { formatFreshness, formatSignedMinutes, formatTime } from "@/lib/format";
import { confidenceLabel, feasibilityLabel, riskStyle } from "@/lib/risk";
import {
  extraDelayToleranceOf,
  formatMinuteValue,
  personalisationExplanation,
  personalisedRequiredOf,
  walkingOriginLabel,
} from "@/lib/personalisation";
import { RiskBadge } from "@/components/risk/risk-badge";
import { BufferBar, RiskMeter } from "@/components/risk/risk-meter";

export function ConnectionCard({
  analysis,
  journeyId,
  defaultOpen = false,
  showAlternatives = true,
}: {
  analysis: ConnectionAnalysis;
  journeyId?: string;
  defaultOpen?: boolean;
  showAlternatives?: boolean;
}) {
  const [open, setOpen] = useState(defaultOpen);
  const style = riskStyle(analysis.risk_level);
  const times = analysis.breakdown?.times;
  const info = analysis.personalisation;
  const walking = analysis.walking_requirement_minutes ?? analysis.transfer_minutes;
  const boarding = analysis.boarding_allowance_minutes;
  const required = personalisedRequiredOf(analysis);
  const tolerance = extraDelayToleranceOf(analysis);
  const beforeHighRisk = analysis.delay_tolerance_before_high_risk_minutes ?? 0;
  const explanation = personalisationExplanation(info);

  return (
    <article
      className={cn(
        "overflow-hidden rounded-[1.35rem] border bg-white shadow-[0_18px_50px_-40px_rgba(6,21,18,0.4)]",
        style.border,
      )}
    >
      <div className="flex flex-wrap items-start justify-between gap-4 border-b border-ink-900/[0.06] p-5 sm:p-6">
        <div className="flex min-w-0 items-start gap-3.5">
          <span
            className={cn(
              "mt-0.5 flex h-10 w-10 shrink-0 items-center justify-center rounded-xl border",
              style.bg,
              style.border,
              style.text,
            )}
          >
            <GitBranch className="h-[18px] w-[18px]" />
          </span>
          <div className="min-w-0">
            <p className="font-mono text-[10px] uppercase tracking-[0.16em] text-ink-400">
              Connection {analysis.from_leg_sequence} → {analysis.to_leg_sequence} ·{" "}
              {analysis.interchange.code}
            </p>
            <h3 className="mt-0.5 text-lg font-semibold tracking-[-0.03em] text-ink-900">
              Transfer at {analysis.interchange.name}
            </h3>
            <p className={cn("mt-1 text-[13px] leading-relaxed", style.text)}>
              {analysis.recommended_action}
            </p>
          </div>
        </div>
        <div className="flex flex-col items-end gap-2">
          <RiskBadge level={analysis.risk_level} score={analysis.risk_score} size="lg" />
          <span className="font-mono text-[10px] uppercase tracking-[0.1em] text-ink-400">
            {feasibilityLabel(analysis.feasibility)} · {confidenceLabel(analysis.confidence)}
          </span>
        </div>
      </div>

      <div className="grid gap-5 p-5 sm:p-6 lg:grid-cols-[1.25fr_0.75fr]">
        <div className="space-y-4">
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-3">
            <Metric
              label="Arrival"
              value={formatTime(times?.estimated_arrival ?? undefined)}
              sub={times?.estimated_arrival ? "estimated" : "no estimate"}
            />
            <Metric
              label="Departure"
              value={formatTime(times?.connecting_departure ?? undefined)}
              sub={`${analysis.boarding_cutoff_minutes} min cutoff`}
            />
            <Metric
              label="Buffer"
              value={
                analysis.connection_buffer_minutes === null
                  ? "—"
                  : formatSignedMinutes(analysis.connection_buffer_minutes)
              }
              sub="after transfer + cutoff"
              tone={
                analysis.connection_buffer_minutes === null
                  ? "muted"
                  : analysis.connection_buffer_minutes < 5
                    ? "critical"
                    : analysis.connection_buffer_minutes < 20
                      ? "warning"
                      : "good"
              }
              className="col-span-2 sm:col-span-1"
            />
          </div>
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-3">
            <Metric
              label="Available time"
              value={formatMinuteValue(analysis.available_transfer_minutes)}
              sub="arrival → onward departure"
            />
            <Metric
              label="Personalised required"
              value={formatMinuteValue(required)}
              sub={`${formatMinuteValue(walking)} walk + ${boarding} board + ${formatMinuteValue(analysis.safety_buffer_minutes)} safety`}
            />
            <Metric
              label="Extra delay tolerated"
              value={tolerance > 0 ? formatMinuteValue(tolerance) : "0 min"}
              sub={
                tolerance > 0
                  ? `${formatMinuteValue(beforeHighRisk)} before High risk`
                  : "no extra delay margin"
              }
              tone={tolerance > 0 ? "good" : "muted"}
              className="col-span-2 sm:col-span-1"
            />
          </div>
          <BufferBar
            available={analysis.usable_transfer_minutes}
            required={analysis.required_transfer_minutes}
            buffer={analysis.connection_buffer_minutes}
          />
          <RiskMeter level={analysis.risk_level} score={analysis.risk_score} compact />
        </div>

        <div className="space-y-2.5 rounded-2xl bg-mist-50 p-4">
          <dl className="space-y-2 text-xs">
            <Row
              label="Walking requirement"
              value={
                walking === null || walking === undefined
                  ? "unknown"
                  : `${formatMinuteValue(walking)} · ${walkingOriginLabel(info?.walking_origin)}`
              }
            />
            <Row
              label="Boarding allowance"
              value={`${formatMinuteValue(boarding)} · ${walkingOriginLabel(info?.boarding_origin)}`}
            />
            <Row
              label="Safety buffer"
              value={`${formatMinuteValue(analysis.safety_buffer_minutes)} · ${walkingOriginLabel(info?.safety_origin)}`}
            />
            <Row
              label="Status freshness"
              value={
                analysis.data_freshness_seconds === null
                  ? "unknown"
                  : formatFreshness(analysis.data_freshness_seconds)
              }
              warn={analysis.is_data_stale}
            />
            <Row
              label="Provider"
              value={
                analysis.breakdown?.data?.is_live
                  ? `${analysis.data_source} (live)`
                  : analysis.data_source === "simulated"
                    ? "simulated provider"
                    : `${analysis.data_source} (not live)`
              }
            />
          </dl>
          {analysis.risk_level === "unknown" ? (
            <p className="rounded-xl border border-ink-900/10 bg-white px-3 py-2 text-[11px] leading-relaxed text-ink-600">
              Unverified (not a confirmed disruption):{" "}
              {analysis.breakdown?.blocking_reason ??
                analysis.reasons[0] ??
                "Essential transfer or status data is missing or stale."}
            </p>
          ) : null}
        </div>
      </div>

      <div className="flex flex-wrap items-center justify-between gap-3 border-t border-ink-900/[0.06] bg-mist-50/70 px-5 py-3 sm:px-6">
        <button
          type="button"
          onClick={() => setOpen((current) => !current)}
          aria-expanded={open}
          className="inline-flex items-center gap-1.5 text-xs font-semibold text-ink-600 transition-colors hover:text-ink-900"
        >
          <Info className="h-3.5 w-3.5" />
          {open ? "Hide calculation" : "Why this result?"}
          <ChevronDown
            className={cn("h-3.5 w-3.5 transition-transform duration-200", open && "rotate-180")}
          />
        </button>
        <div className="flex items-center gap-3">
          {showAlternatives && analysis.alternatives.length > 0 ? (
            <span className="font-mono text-[10px] uppercase tracking-[0.1em] text-signal-700">
              {analysis.alternatives.length} alternative
              {analysis.alternatives.length === 1 ? "" : "s"}
            </span>
          ) : null}
          {journeyId ? (
            <Link
              href={`/journeys/${journeyId}`}
              className="inline-flex items-center gap-1 text-xs font-semibold text-ink-700 hover:text-signal-700"
            >
              Journey <ArrowRight className="h-3.5 w-3.5" />
            </Link>
          ) : null}
        </div>
      </div>

      {open ? (
        <div className="border-t border-ink-900/[0.06] bg-white px-5 py-5 sm:px-6">
          <div className="grid gap-6 lg:grid-cols-2">
            <div>
              <h4 className="font-mono text-[10px] font-semibold uppercase tracking-[0.16em] text-ink-400">
                Evidence
              </h4>
              <ul className="mt-3 space-y-2.5">
                {analysis.reasons.map((reason, index) => (
                  <li key={index} className="flex items-start gap-2.5 text-xs leading-relaxed text-ink-600">
                    <span className={cn("mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full", style.dot)} />
                    {reason}
                  </li>
                ))}
              </ul>
            </div>
            <div>
              <h4 className="font-mono text-[10px] font-semibold uppercase tracking-[0.16em] text-ink-400">
                Deterministic calculation
              </h4>
              <div className="mt-3 overflow-hidden rounded-xl border border-ink-900/10">
                <Calc label="Available time" value={analysis.available_transfer_minutes} />
                <Calc label="Walking requirement" value={walking} />
                <Calc label="Boarding allowance" value={boarding} />
                <Calc label="Safety buffer" value={analysis.safety_buffer_minutes} />
                <Calc
                  label="Personalised required time"
                  value={required}
                  emphasis
                />
                <Calc
                  label="Final connection buffer"
                  value={analysis.connection_buffer_minutes}
                  emphasis
                />
                <Calc
                  label="Extra delay tolerated"
                  value={tolerance}
                />
              </div>
              {explanation.length ? (
                <div className="mt-3 rounded-xl border border-ink-900/10 bg-mist-50 px-3 py-2.5">
                  <p className="font-mono text-[9px] font-semibold uppercase tracking-[0.14em] text-ink-400">
                    Where these values come from
                  </p>
                  <ul className="mt-2 space-y-1.5">
                    {explanation.map((line, index) => (
                      <li key={index} className="text-[11px] leading-relaxed text-ink-500">
                        {line}
                      </li>
                    ))}
                  </ul>
                </div>
              ) : null}
              <p className="mt-2.5 flex items-start gap-1.5 text-[11px] leading-relaxed text-ink-400">
                <ShieldCheck className="mt-0.5 h-3 w-3 shrink-0" />
                Thresholds: caution below {analysis.thresholds.caution_buffer_minutes ?? 20} min,
                high risk below {analysis.thresholds.high_risk_buffer_minutes ?? 5} min. Unknown
                inputs never default to zero. Extra delay tolerance assumes the onward train
                departs as currently estimated.
              </p>
            </div>
          </div>
        </div>
      ) : null}
    </article>
  );
}

function Metric({
  label,
  value,
  sub,
  tone = "default",
  className,
}: {
  label: string;
  value: string;
  sub?: string;
  tone?: "default" | "good" | "warning" | "critical" | "muted";
  className?: string;
}) {
  return (
    <div className={cn("rounded-xl border border-ink-900/[0.07] bg-mist-50 px-3.5 py-2.5", className)}>
      <p className="font-mono text-[9px] uppercase tracking-[0.14em] text-ink-400">{label}</p>
      <p
        className={cn(
          "mt-0.5 font-mono text-xl font-semibold tabular-nums tracking-[-0.03em]",
          tone === "default" && "text-ink-900",
          tone === "good" && "text-signal-700",
          tone === "warning" && "text-amber-ink",
          tone === "critical" && "text-[#b02446]",
          tone === "muted" && "text-ink-400",
        )}
      >
        {value}
      </p>
      {sub ? <p className="mt-0.5 text-[10px] text-ink-400">{sub}</p> : null}
    </div>
  );
}

function Row({
  label,
  value,
  warn = false,
}: {
  label: string;
  value: string;
  warn?: boolean;
}) {
  return (
    <div className="flex items-center justify-between gap-3">
      <dt className="text-ink-400">{label}</dt>
      <dd
        className={cn(
          "font-mono text-[11px] font-medium",
          warn ? "text-[#8a5a00]" : "text-ink-700",
        )}
      >
        {warn ? "stale · " : ""}
        {value}
      </dd>
    </div>
  );
}

function Calc({
  label,
  value,
  emphasis = false,
}: {
  label: string;
  value: number | null | undefined;
  emphasis?: boolean;
}) {
  return (
    <div
      className={cn(
        "flex items-center justify-between gap-3 px-3 py-2 text-[11px] [&+&]:border-t [&+&]:border-ink-900/[0.06]",
        emphasis ? "bg-mist-50 font-semibold text-ink-900" : "text-ink-500",
      )}
    >
      <span>{label}</span>
      <span className="font-mono tabular-nums">
        {value === null || value === undefined ? "—" : `${Math.round(value * 10) / 10} min`}
      </span>
    </div>
  );
}

export function ConnectionWarning({ analysis }: { analysis: ConnectionAnalysis }) {
  if (analysis.risk_level === "safe") {
    return null;
  }
  return (
    <div className="flex items-start gap-2 rounded-xl border border-[#f0d69b] bg-amber-mist/70 px-3.5 py-2.5 text-xs text-amber-ink">
      {analysis.risk_level === "missed" ? (
        <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
      ) : (
        <Clock3 className="mt-0.5 h-4 w-4 shrink-0" />
      )}
      <span className="leading-relaxed">{analysis.recommended_action}</span>
    </div>
  );
}

export function TrainLegPill({
  number,
  name,
  from,
  to,
}: {
  number: string;
  name: string;
  from: string;
  to: string;
}) {
  return (
    <div className="flex items-center gap-2.5 rounded-xl border border-ink-900/[0.08] bg-white px-3 py-2">
      <TrainFront className="h-4 w-4 text-signal-600" />
      <div className="min-w-0">
        <p className="truncate text-xs font-semibold text-ink-800">
          {number} · {name}
        </p>
        <p className="font-mono text-[10px] text-ink-400">
          {from} → {to}
        </p>
      </div>
    </div>
  );
}
