"use client";

import { useState } from "react";
import Link from "next/link";
import useSWR from "swr";
import {
  ArrowRight,
  Check,
  ChevronDown,
  Clock3,
  Info,
  LifeBuoy,
  RefreshCw,
  ShieldCheck,
  Sparkles,
  Ticket,
  TrainFront,
  TriangleAlert,
  UserRound,
} from "lucide-react";
import { api } from "@/services/api";
import { ApiError } from "@/lib/api";
import type { Alternative, JourneyDetail, RescueState } from "@/types/api";
import { cn } from "@/lib/cn";
import { formatDate, formatSignedMinutes, formatTime } from "@/lib/format";
import { useToast } from "@/components/ui/toast";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { RiskBadge } from "@/components/risk/risk-badge";

function minutesLabel(value: number | null | undefined): string {
  if (value === null || value === undefined) return "unknown";
  const rounded = Math.round(value);
  if (rounded < 60) return `${rounded} min`;
  const hours = Math.floor(rounded / 60);
  const minutes = rounded % 60;
  return minutes ? `${hours} h ${minutes} min` : `${hours} h`;
}

function feasibilityTone(feasibility: string): "signal" | "amber" | "outline" {
  if (feasibility === "feasible") return "signal";
  if (feasibility === "marginal") return "amber";
  return "outline";
}

function feasibilityText(feasibility: string): string {
  if (feasibility === "feasible") return "Feasible";
  if (feasibility === "marginal") return "Tight margin";
  return feasibility;
}

export function RescuePanel({
  journeyId,
  journey,
  onChanged,
}: {
  journeyId: string;
  journey: JourneyDetail;
  onChanged: () => Promise<void>;
}) {
  const { toast } = useToast();
  const { data, error, mutate } = useSWR<RescueState>(
    `/journeys/${journeyId}/rescue`,
    () => api.rescue(journeyId),
  );
  const [selected, setSelected] = useState<{
    analysisId: string;
    alternativeId: string;
    trainNumber: string;
  } | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [rulesOpen, setRulesOpen] = useState(false);

  if (error) {
    return (
      <div className="rounded-2xl border border-[#f0d69b] bg-amber-mist/60 px-4 py-3 text-[11px] text-amber-ink">
        <p className="flex items-center gap-2 font-semibold">
          <TriangleAlert className="h-3.5 w-3.5" /> Rescue Mode could not load.
        </p>
        <button
          type="button"
          onClick={() => mutate()}
          className="mt-1 font-semibold underline underline-offset-2"
        >
          Try again
        </button>
      </div>
    );
  }
  if (!data || (!data.activated && !data.active_replan)) return null;

  async function recheck() {
    setBusy("recheck");
    try {
      await api.refreshJourney(journeyId);
      await Promise.all([mutate(), onChanged()]);
      toast({
        title: "Rescue Mode refreshed",
        message: "Alternatives and connection risk were recalculated from fresh provider data.",
        tone: "success",
      });
    } catch (caught) {
      toast({
        title: "Recheck failed",
        message: caught instanceof Error ? caught.message : "Unknown error",
        tone: "error",
      });
    } finally {
      setBusy(null);
    }
  }

  async function confirmReplan() {
    if (!selected) return;
    setBusy("replan");
    try {
      const result = await api.replan(journeyId, {
        analysis_id: selected.analysisId,
        alternative_id: selected.alternativeId,
        confirm: true,
      });
      setSelected(null);
      await Promise.all([mutate(), onChanged()]);
      toast({
        title: `Replanned to ${result.replan.alternative_train.number}`,
        message:
          "Your journey and monitoring now use the new train. Ticket availability was not checked.",
        tone: "success",
      });
    } catch (caught) {
      const apiError = caught instanceof ApiError ? caught : null;
      setSelected(null);
      await Promise.all([mutate(), onChanged()]);
      toast({
        title:
          apiError?.code === "analysis_stale"
            ? "Recommendations were out of date"
            : "Replan not applied",
        message: caught instanceof Error ? caught.message : "Unknown error",
        tone: "error",
      });
    } finally {
      setBusy(null);
    }
  }

  const activeReplan = data.active_replan;
  const profileLabel = data.profile
    ? `${data.profile.name} · ${data.profile.origin === "journey" ? "assigned to this journey" : "default profile"}`
    : "Legacy transfer settings (no profile)";

  return (
    <section
      aria-label="Rescue Mode"
      data-testid="rescue-mode"
      className="overflow-hidden rounded-[1.6rem] border border-[#263a5c] bg-[#0b1426] text-white shadow-[0_32px_90px_-52px_rgba(10,24,48,0.95)]"
    >
      <div className="relative">
        <div
          aria-hidden
          className="pointer-events-none absolute inset-0 bg-[radial-gradient(ellipse_at_top_left,rgba(246,178,74,0.18),transparent_55%),radial-gradient(ellipse_at_bottom_right,rgba(88,162,255,0.16),transparent_60%)]"
        />
        <div
          className={cn(
            "relative h-1 w-full",
            data.activated
              ? "bg-gradient-to-r from-[#f6b24a] via-[#ee7d52] to-[#d9485f]"
              : "bg-gradient-to-r from-[#49d6a5] via-[#59b4ff] to-[#8b8cff]",
          )}
        />
        <div className="relative p-5 sm:p-6">
          <div className="flex flex-wrap items-start justify-between gap-4">
            <div className="flex min-w-0 items-start gap-3.5">
              <span
                className={cn(
                  "flex h-11 w-11 shrink-0 items-center justify-center rounded-2xl shadow-lg",
                  data.activated
                    ? "bg-gradient-to-br from-[#f9c56b] to-[#e8694b] text-[#172033]"
                    : "bg-gradient-to-br from-[#6ee7bd] to-[#5aa8ff] text-[#0e2233]",
                )}
              >
                {data.activated ? (
                  <LifeBuoy className="h-5 w-5" />
                ) : (
                  <ShieldCheck className="h-5 w-5" />
                )}
              </span>
              <div className="min-w-0">
                <p className="flex flex-wrap items-center gap-2 font-mono text-[9px] uppercase tracking-[0.2em] text-white/50">
                  {data.activated ? "Intelligent Rescue Mode" : "Rescue Mode · Recovery applied"}
                  <span
                    className={cn(
                      "inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[9px] font-semibold tracking-[0.12em]",
                      data.activated
                        ? "bg-[#f6b24a]/15 text-[#f9c978]"
                        : "bg-[#6ee7bd]/15 text-[#8ef0cd]",
                    )}
                  >
                    <span
                      className={cn(
                        "h-1.5 w-1.5 rounded-full",
                        data.activated ? "bg-[#f6b24a]" : "bg-[#6ee7bd]",
                      )}
                    />
                    {data.activated ? "ACTIVE" : "REPLANNED"}
                  </span>
                </p>
                <h2 className="mt-1.5 text-balance text-[clamp(1.2rem,2.2vw,1.55rem)] font-semibold leading-tight tracking-[-0.035em]">
                  {data.headline}
                </h2>
                <p className="mt-1.5 max-w-2xl text-[12px] leading-relaxed text-white/65">
                  {data.summary}
                </p>
              </div>
            </div>
            <div className="flex min-w-0 max-w-full items-center gap-2">
              <div className="flex min-w-0 items-center gap-2 rounded-full border border-white/10 bg-white/[0.05] py-1 pl-2.5 pr-1 text-[10px] text-white/70">
                <UserRound className="h-3 w-3 text-white/45" />
                <span className="max-w-[220px] min-w-0 wrap-anywhere">{profileLabel}</span>
                <Link
                  href="/profiles"
                  className="rounded-full bg-white/10 px-2.5 py-1 text-[10px] font-semibold text-white/85 transition-colors hover:bg-white/20"
                >
                  Change
                </Link>
              </div>
              <button
                type="button"
                onClick={recheck}
                disabled={Boolean(busy)}
                aria-label="Recheck Rescue Mode"
                className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full border border-white/10 bg-white/[0.05] text-white/70 transition-colors hover:bg-white/15 hover:text-white disabled:opacity-40"
              >
                <RefreshCw className={cn("h-3.5 w-3.5", busy === "recheck" && "animate-spin")} />
              </button>
            </div>
          </div>

          {activeReplan && !data.activated ? (
            <AppliedReplanCard replan={activeReplan} />
          ) : null}
        </div>
      </div>

      {data.activated ? (
        <div className="space-y-4 border-t border-white/[0.07] bg-black/20 p-5 sm:p-6">
          {activeReplan ? <AppliedReplanCard replan={activeReplan} compact /> : null}
          {data.connections.map((connection, index) => {
            const analysis = connection.analysis;
            const alternatives = analysis.alternatives;
            const oldOnward = journey.legs.find((leg) => leg.id === analysis.to_leg_id);
            return (
              <div key={analysis.id} className="space-y-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-mono text-[10px] uppercase tracking-[0.16em] text-white/45">
                      Disrupted connection {index + 1} · transfer at {analysis.interchange.code}
                    </span>
                    <RiskBadge level={analysis.risk_level} score={analysis.risk_score} size="sm" />
                  </div>
                  <span className="font-mono text-[10px] text-white/45">
                    {analysis.from_leg_sequence} → {analysis.to_leg_sequence} · need{" "}
                    {analysis.personalised_required_minutes ?? "—"} min · margin{" "}
                    {analysis.connection_buffer_minutes === null
                      ? "—"
                      : formatSignedMinutes(analysis.connection_buffer_minutes)}
                  </span>
                </div>

                {alternatives.length ? (
                  <>
                    <div className="overflow-hidden rounded-2xl border border-white/10 bg-white/[0.04] px-3.5 py-2.5">
                      <p className="flex items-start gap-2 text-[11px] leading-relaxed text-[#f9d9a4]">
                        <Sparkles className="mt-0.5 h-3.5 w-3.5 shrink-0" />
                        {connection.message}
                      </p>
                    </div>
                    <ol className="space-y-3">
                      {alternatives.map((alternative) => (
                        <RescueAlternativeCard
                          key={alternative.id}
                          alternative={alternative}
                          oldTrainNumber={oldOnward?.train.number ?? null}
                          fromCode={alternative.from_station.code}
                          toCode={alternative.to_station.code}
                          selected={
                            selected?.analysisId === analysis.id &&
                            selected.alternativeId === alternative.id
                          }
                          busy={busy}
                          onSelect={() =>
                            setSelected(
                              selected?.alternativeId === alternative.id
                                ? null
                                : {
                                    analysisId: analysis.id,
                                    alternativeId: alternative.id,
                                    trainNumber: alternative.train.number,
                                  },
                            )
                          }
                          onCancel={() => setSelected(null)}
                          onConfirm={confirmReplan}
                        />
                      ))}
                    </ol>
                  </>
                ) : (
                  <div className="rounded-2xl border border-dashed border-white/20 bg-white/[0.04] p-4 sm:p-5">
                    <div className="flex items-start gap-3">
                      <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-[#f6b24a]/15 text-[#f9c978]">
                        <TriangleAlert className="h-4 w-4" />
                      </span>
                      <div className="min-w-0">
                        <p className="text-xs font-semibold text-white/90">
                          {connection.provider_available
                            ? "No feasible alternative right now"
                            : "Provider data unavailable for alternatives"}
                        </p>
                        <p className="mt-1 text-[11px] leading-relaxed text-white/60">
                          {connection.message}
                        </p>
                        <p className="mt-2 text-[11px] leading-relaxed text-white/45">
                          Fog Mode does not invent a train, seat or delay. Recheck when the
                          provider has fresh data, or adjust your transfer profile if your real
                          walking time is different.
                        </p>
                        <div className="mt-3 flex flex-wrap items-center gap-2">
                          <Button
                            variant="secondary"
                            size="sm"
                            loading={busy === "recheck"}
                            onClick={recheck}
                            icon={<RefreshCw className="h-3.5 w-3.5" />}
                          >
                            Recheck now
                          </Button>
                          <Link
                            href="/profiles"
                            className="inline-flex items-center gap-1 text-[11px] font-semibold text-white/70 underline underline-offset-4 hover:text-white"
                          >
                            Review transfer profile <ArrowRight className="h-3 w-3" />
                          </Link>
                        </div>
                      </div>
                    </div>
                  </div>
                )}
              </div>
            );
          })}
        </div>
      ) : null}

      <div className="border-t border-white/[0.07] bg-[#0a1222]/80 px-5 py-4 sm:px-6">
        {activeReplan && data.activated ? (
          <div className="mb-3">
            <AppliedReplanCard replan={activeReplan} compact />
          </div>
        ) : null}
        <p className="flex items-start gap-2 text-[11px] leading-relaxed text-white/60">
          <Ticket className="mt-0.5 h-3.5 w-3.5 shrink-0 text-white/40" />
          <span>
            <span className="font-semibold text-white/80">Ticket availability is not checked.</span>{" "}
            {data.ticket_disclaimer}
          </span>
        </p>
        <button
          type="button"
          onClick={() => setRulesOpen((open) => !open)}
          aria-expanded={rulesOpen}
          className="mt-3 inline-flex items-center gap-1.5 text-[10px] font-semibold uppercase tracking-[0.12em] text-white/45 transition-colors hover:text-white/80"
        >
          <Info className="h-3 w-3" />
          How Rescue Mode ranks alternatives
          <ChevronDown
            className={cn("h-3 w-3 transition-transform", rulesOpen && "rotate-180")}
          />
        </button>
        {rulesOpen ? (
          <div className="mt-2.5 space-y-2 rounded-xl border border-white/10 bg-white/[0.03] p-3.5">
            <p className="text-[11px] leading-relaxed text-white/60">{data.data_note}</p>
            <ul className="space-y-1.5">
              {data.rules.map((rule) => (
                <li key={rule} className="flex items-start gap-2 text-[11px] text-white/55">
                  <span className="mt-1.5 h-1 w-1 shrink-0 rounded-full bg-white/40" />
                  {rule}
                </li>
              ))}
            </ul>
          </div>
        ) : null}
      </div>
    </section>
  );
}

function RescueAlternativeCard({
  alternative,
  oldTrainNumber,
  fromCode,
  toCode,
  selected,
  busy,
  onSelect,
  onCancel,
  onConfirm,
}: {
  alternative: Alternative;
  oldTrainNumber: string | null;
  fromCode: string;
  toCode: string;
  selected: boolean;
  busy: string | null;
  onSelect: () => void;
  onCancel: () => void;
  onConfirm: () => void;
}) {
  const basis =
    alternative.data_basis === "fresh_running" ? "fresh_running" : "timetable_only";
  const estimatedDeparture =
    alternative.estimated_departure ?? alternative.scheduled_departure;
  const estimatedArrival = alternative.estimated_arrival ?? alternative.scheduled_arrival;
  const delayDiffers = estimatedDeparture !== alternative.scheduled_departure;
  const buffer = alternative.transfer_buffer_minutes;
  const feasible = alternative.feasibility === "feasible";
  const canReplan = alternative.can_replan !== false;

  return (
    <li
      data-testid={`rescue-alternative-${alternative.train.number}`}
      className={cn(
        "overflow-hidden rounded-2xl border bg-white text-ink-900 shadow-[0_20px_50px_-40px_rgba(0,0,0,0.7)] transition-shadow",
        selected ? "border-[#f0b24a] ring-2 ring-[#f6b24a]/35" : "border-white/10",
      )}
    >
      <div className="p-4 sm:p-5">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="flex min-w-0 items-start gap-3">
            <span
              className={cn(
                "flex h-9 w-9 shrink-0 items-center justify-center rounded-xl font-mono text-xs font-semibold",
                feasible
                  ? "bg-signal-50 text-signal-700"
                  : "bg-amber-mist text-[#8a5a00]",
              )}
            >
              #{alternative.rank}
            </span>
            <div className="min-w-0">
              <div className="flex flex-wrap items-center gap-2">
                <p className="text-sm font-semibold tracking-[-0.02em] text-ink-900">
                  {alternative.train.number} · {alternative.train.name}
                </p>
                <Badge tone={feasibilityTone(alternative.feasibility)} className="px-2 py-0">
                  {feasibilityText(alternative.feasibility)}
                </Badge>
              </div>
              <p className="mt-1 flex flex-wrap items-center gap-x-2 gap-y-1 font-mono text-[10px] text-ink-500">
                <TrainFront className="h-3 w-3 text-ink-300" />
                {fromCode} → {toCode}
                <span className="text-ink-300">·</span>
                {formatDate(estimatedDeparture)}
                <span className="text-ink-300">·</span>
                Direct, no extra transfer
              </p>
            </div>
          </div>
          <div className="flex flex-col items-start gap-1.5 sm:items-end">
            <span
              className={cn(
                "inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 font-mono text-[9px] font-semibold uppercase tracking-[0.1em]",
                basis === "fresh_running"
                  ? "bg-signal-50 text-signal-700"
                  : "bg-[#eef2f8] text-[#3d5375]",
              )}
            >
              <span
                className={cn(
                  "h-1.5 w-1.5 rounded-full",
                  basis === "fresh_running" ? "bg-signal-600" : "bg-[#6d84a8]",
                )}
              />
              {basis === "fresh_running"
                ? alternative.is_live
                  ? "Live running status"
                  : "Current running status · simulated"
                : "Timetable only · verify before travel"}
            </span>
            <span className="font-mono text-[9px] uppercase tracking-[0.1em] text-ink-300">
              {alternative.is_live ? "live provider" : "simulated provider"} · ticket
              availability not checked
            </span>
          </div>
        </div>

        <div className="mt-4 grid grid-cols-2 gap-2.5 sm:grid-cols-4">
          <div className="rounded-xl border border-ink-900/[0.07] bg-mist-50 px-3 py-2.5">
            <p className="font-mono text-[9px] uppercase tracking-[0.14em] text-ink-400">
              Departs {fromCode}
            </p>
            <p className="mt-0.5 font-mono text-lg font-semibold tabular-nums tracking-[-0.03em] text-ink-900">
              {formatTime(estimatedDeparture)}
            </p>
            <p className="mt-0.5 text-[10px] text-ink-400">
              {delayDiffers
                ? `scheduled ${formatTime(alternative.scheduled_departure)}`
                : basis === "fresh_running"
                  ? "as currently estimated"
                  : "scheduled timetable"}
            </p>
          </div>
          <div className="rounded-xl border border-ink-900/[0.07] bg-mist-50 px-3 py-2.5">
            <p className="font-mono text-[9px] uppercase tracking-[0.14em] text-ink-400">
              Reaches {toCode}
            </p>
            <p className="mt-0.5 font-mono text-lg font-semibold tabular-nums tracking-[-0.03em] text-ink-900">
              {formatTime(estimatedArrival)}
            </p>
            <p className="mt-0.5 text-[10px] text-ink-400">
              {formatDate(estimatedArrival)}
            </p>
          </div>
          <div className="rounded-xl border border-ink-900/[0.07] bg-mist-50 px-3 py-2.5">
            <p className="font-mono text-[9px] uppercase tracking-[0.14em] text-ink-400">
              Your buffer
            </p>
            <p
              className={cn(
                "mt-0.5 font-mono text-lg font-semibold tabular-nums tracking-[-0.03em]",
                feasible ? "text-signal-700" : "text-[#8a5a00]",
              )}
            >
              {buffer === null ? "unknown" : formatSignedMinutes(buffer)}
            </p>
            <p className="mt-0.5 text-[10px] text-ink-400">after your requirements</p>
          </div>
          <div className="rounded-xl border border-ink-900/[0.07] bg-mist-50 px-3 py-2.5">
            <p className="font-mono text-[9px] uppercase tracking-[0.14em] text-ink-400">
              Wait after arrival
            </p>
            <p className="mt-0.5 font-mono text-lg font-semibold tabular-nums tracking-[-0.03em] text-ink-900">
              {minutesLabel(alternative.waiting_minutes)}
            </p>
            <p className="mt-0.5 flex items-center gap-1 text-[10px] text-ink-400">
              <Clock3 className="h-2.5 w-2.5" /> from estimated arrival
            </p>
          </div>
        </div>

        <div className="mt-3 rounded-xl border border-ink-900/[0.06] bg-white px-3.5 py-2.5">
          <p className="text-[11px] font-medium text-ink-700">
            Needs{" "}
            <span className="font-mono font-semibold text-ink-900">
              {alternative.personalised_required_minutes ?? "—"} min
            </span>{" "}
            = walk {alternative.walking_requirement_minutes ?? "—"} + boarding{" "}
            {alternative.boarding_allowance_minutes ?? "—"} + safety{" "}
            {alternative.safety_buffer_minutes ?? "—"} min
          </p>
          <details className="mt-1 text-xs text-ink-600">
            <summary className="cursor-pointer py-1 font-semibold">Why this train?</summary>
            <p className="leading-relaxed">{alternative.reason}</p>
          </details>
        </div>

        <div className="mt-3.5 flex flex-wrap items-center justify-between gap-3">
          <p className="text-[10px] leading-relaxed text-ink-400">
            Plan change only. No ticket is booked.
          </p>
          <Button
            variant={selected ? "ghost" : "primary"}
            size="sm"
            aria-expanded={selected}
            onClick={onSelect}
            disabled={!canReplan || Boolean(busy)}
            icon={selected ? <Check className="h-3.5 w-3.5" /> : undefined}
          >
            {selected ? "Hide confirmation" : `Choose ${alternative.train.number}`}
          </Button>
        </div>
      </div>

      {selected ? (
        <div
          role="group"
          aria-label={`Confirm replan to ${alternative.train.number}`}
          className="border-t border-[#f0d69b] bg-[#fdf7e7] px-4 py-4 sm:px-5"
        >
          <p className="text-xs font-semibold text-[#5c3d00]">
            Confirm replan to {alternative.train.number} · {alternative.train.name}
          </p>
          <ul className="mt-2 grid gap-1.5 sm:grid-cols-2">
            <li className="flex items-start gap-1.5 text-[11px] leading-relaxed text-[#6b4a08]">
              <span className="mt-1.5 h-1 w-1 shrink-0 rounded-full bg-[#b07b10]" />
              Replace{" "}
              {oldTrainNumber ? `${oldTrainNumber} ` : ""}
              on {fromCode} → {toCode} with {alternative.train.number}.
            </li>
            <li className="flex items-start gap-1.5 text-[11px] leading-relaxed text-[#6b4a08]">
              <span className="mt-1.5 h-1 w-1 shrink-0 rounded-full bg-[#b07b10]" />
              Journey legs, risk and background monitoring switch to the new train.
            </li>
            <li className="flex items-start gap-1.5 text-[11px] leading-relaxed text-[#6b4a08]">
              <span className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-[#b07b10]" />
              Booking details for the replaced train are invalidated and cleared.
            </li>
            <li className="flex items-start gap-1.5 text-[11px] leading-relaxed text-[#6b4a08]">
              <span className="mt-1.5 h-1 w-1 shrink-0 rounded-full bg-[#b07b10]" />
              Ticket availability and fares are not checked. Buy a valid ticket separately.
            </li>
          </ul>
          <div className="mt-3 flex flex-wrap items-center gap-2">
            <Button
              variant="primary"
              size="sm"
              loading={busy === "replan"}
              onClick={onConfirm}
            >
              Confirm replan to {alternative.train.number}
            </Button>
            <Button variant="ghost" size="sm" onClick={onCancel} disabled={busy === "replan"}>
              Cancel
            </Button>
          </div>
        </div>
      ) : null}
    </li>
  );
}

function AppliedReplanCard({
  replan,
  compact = false,
}: {
  replan: NonNullable<RescueState["active_replan"]>;
  compact?: boolean;
}) {
  const previous = replan.previous_onward;
  const invalidated = replan.invalidated_booking;
  return (
    <div
      className={cn(
        "mt-4 rounded-2xl border border-[#6ee7bd]/25 bg-[#6ee7bd]/[0.07] p-4",
        compact && "mt-0 border-white/10 bg-white/[0.04]",
      )}
    >
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="flex items-start gap-3">
          <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-[#6ee7bd]/15 text-[#8ef0cd]">
            <ShieldCheck className="h-4 w-4" />
          </span>
          <div>
            <p className="font-mono text-[9px] uppercase tracking-[0.16em] text-[#8ef0cd]/80">
              Recovery applied · passenger confirmed
            </p>
            <p className="mt-0.5 text-sm font-semibold tracking-[-0.02em] text-white">
              {replan.alternative_train.number} · {replan.alternative_train.name}
            </p>
            <p className="mt-0.5 font-mono text-[10px] text-white/60">
              {formatDate(replan.scheduled_departure)} · {replan.from_station.code} {formatTime(replan.scheduled_departure)} →{" "}
              {replan.to_station.code} {formatTime(replan.scheduled_arrival)} ·{" "}
              {formatDate(replan.scheduled_arrival)}
            </p>
          </div>
        </div>
        <div className="text-right font-mono text-[9px] uppercase tracking-[0.1em] text-white/45">
          <p>Replaced {previous.train_number ?? "booked train"}</p>
          <p className="mt-0.5">confirmed {new Date(replan.confirmed_at).toLocaleString()}</p>
        </div>
      </div>
      <div className="mt-3 grid gap-2 sm:grid-cols-2">
        <p className="rounded-xl border border-white/10 bg-black/15 px-3 py-2 text-[11px] leading-relaxed text-white/65">
          <span className="font-semibold text-white/85">Old booking invalidated: </span>
          {invalidated.message ??
            "Any booking for the replaced train is no longer valid for the new plan."}
        </p>
        <p className="rounded-xl border border-white/10 bg-black/15 px-3 py-2 text-[11px] leading-relaxed text-white/65">
          <span className="font-semibold text-white/85">Monitoring updated: </span>
          Future background checks now follow {replan.alternative_train.number}. Seat and ticket
          availability were not checked.
        </p>
      </div>
    </div>
  );
}
