"use client";

import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import useSWR, { useSWRConfig } from "swr";
import {
  ArrowLeft,
  ArrowRight,
  Check,
  Clock3,
  FlaskConical,
  GitBranch,
  MapPin,
  MoreHorizontal,
  RefreshCw,
  ShieldCheck,
  Trash2,
  TrainFront,
  TriangleAlert,
} from "lucide-react";
import { api } from "@/services/api";
import type { JourneyDetail } from "@/types/api";
import { cn } from "@/lib/cn";
import { formatDateLong, formatDuration, formatTime } from "@/lib/format";
import { riskStyle } from "@/lib/risk";
import {
  dataSourceLabel,
  dataSourceProviderLabel,
  journeyDelayLabel,
  legsDataSource,
} from "@/lib/train";
import { useToast } from "@/components/ui/toast";
import { Button, buttonClass } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Card, CardHeader, EmptyState } from "@/components/ui/card";
import { ErrorState, PageSkeleton } from "@/components/ui/skeleton";
import { FreshnessFrom } from "@/components/ui/relative-time";
import { RiskBadge } from "@/components/risk/risk-badge";
import { RiskMeter } from "@/components/risk/risk-meter";
import { DataSourceBanner } from "@/components/risk/data-source";
import { TravelStrip } from "@/components/journeys/travel-strip";
import { ConnectionCard } from "@/components/risk/connection-card";
import { LegTimeline } from "@/components/journeys/leg-timeline";
import { JourneyProfileCard } from "@/components/personalisation/journey-profile-card";
import { RescuePanel } from "@/components/rescue/rescue-panel";
import { CompanionPanel } from "@/components/companion/companion-panel";

export default function JourneyDetailPage() {
  const params = useParams<{ id: string }>();
  const id = params.id;
  const router = useRouter();
  const { toast } = useToast();
  const { mutate: globalMutate } = useSWRConfig();
  const { data: journey, error, isLoading, mutate } = useSWR<JourneyDetail>(
    id ? `/journeys/${id}` : null,
    () => api.journey(id),
  );
  const [busy, setBusy] = useState<string | null>(null);
  const [menuOpen, setMenuOpen] = useState(false);
  const menuContainerRef = useRef<HTMLDivElement>(null);
  const menuButtonRef = useRef<HTMLButtonElement>(null);
  const menuRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!menuOpen) return;
    const enabledItems = () =>
      Array.from(
        menuRef.current?.querySelectorAll<HTMLButtonElement>(
          '[role="menuitem"]:not(:disabled)',
        ) ?? [],
      );
    enabledItems()[0]?.focus();
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        event.preventDefault();
        setMenuOpen(false);
        menuButtonRef.current?.focus();
        return;
      }
      if (event.key === "ArrowDown" || event.key === "ArrowUp") {
        const items = enabledItems();
        if (!items.length) return;
        event.preventDefault();
        const current = items.indexOf(document.activeElement as HTMLButtonElement);
        const next =
          event.key === "ArrowDown"
            ? (current + 1) % items.length
            : (current - 1 + items.length) % items.length;
        items[next]?.focus();
      }
    };
    const onPointerDown = (event: PointerEvent) => {
      if (menuContainerRef.current && !menuContainerRef.current.contains(event.target as Node)) {
        setMenuOpen(false);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    window.addEventListener("pointerdown", onPointerDown);
    return () => {
      window.removeEventListener("keydown", onKeyDown);
      window.removeEventListener("pointerdown", onPointerDown);
    };
  }, [menuOpen]);

  async function revalidateAll() {
    // Clearing the journey cache unmounts the companion during confirmed replans.
    await globalMutate((key) => typeof key === "string");
  }

  async function refresh() {
    setBusy("refresh");
    try {
      const result = await api.refreshJourney(id);
      await revalidateAll();
      toast({
        title: "Journey refreshed",
        message:
          result.notifications_created > 0
            ? `${result.notifications_created} new notification${
                result.notifications_created === 1 ? "" : "s"
              } generated.`
            : "Analysis updated. No new alerts were needed.",
        tone: "success",
      });
    } catch (caught) {
      toast({
        title: "Refresh failed",
        message: caught instanceof Error ? caught.message : "Unknown error",
        tone: "error",
      });
    } finally {
      setBusy(null);
    }
  }

  async function updateStatus(status: string) {
    setBusy("status");
    try {
      await api.updateJourney(id, { status });
      await revalidateAll();
      toast({ title: `Journey marked ${status}`, tone: "success" });
    } catch (caught) {
      toast({
        title: "Could not update",
        message: caught instanceof Error ? caught.message : "Unknown error",
        tone: "error",
      });
    } finally {
      setBusy(null);
    }
  }

  async function remove() {
    if (!window.confirm(`Delete “${journey?.name ?? "this journey"}”? This cannot be undone.`)) {
      return;
    }
    setBusy("delete");
    try {
      await api.deleteJourney(id);
      await globalMutate((key) => typeof key === "string", undefined, { revalidate: true });
      toast({ title: "Journey deleted", tone: "success" });
      router.push("/journeys");
    } catch (caught) {
      toast({
        title: "Delete failed",
        message: caught instanceof Error ? caught.message : "Unknown error",
        tone: "error",
      });
      setBusy(null);
    }
  }

  async function simulate(minutes: number) {
    if (!journey) return;
    const firstLeg = journey.legs[0];
    setBusy(`simulate-${minutes}`);
    try {
      const result =
        minutes === 0
          ? await api.resetJourney(id)
          : await api.simulateDelay(id, {
              delay_minutes: minutes,
              train_number: firstLeg?.train.number,
              confidence: 0.9,
              note: `Delay injected from journey detail (${minutes} min). Simulated.`,
            });
      await revalidateAll();
      toast({
        title: minutes === 0 ? "Delay reset" : `${minutes} min delay simulated`,
        message: `Worst connection is now ${result.journey.worst_risk_label.toLowerCase()}. ${
          result.notifications_created.length
        } notification(s) created.`,
        tone: minutes >= 75 ? "info" : "success",
      });
    } catch (caught) {
      toast({
        title: "Simulation failed",
        message: caught instanceof Error ? caught.message : "Unknown error",
        tone: "error",
      });
    } finally {
      setBusy(null);
    }
  }

  async function updateMonitoring(action: "activate" | "pause" | "resume" | "stop") {
    setBusy(`monitor:${action}`);
    try {
      const fn =
        action === "activate"
          ? api.activateMonitoring
          : action === "pause"
            ? api.pauseMonitoring
            : action === "resume"
              ? api.resumeMonitoring
              : api.stopMonitoring;
      await fn(id);
      await revalidateAll();
      toast({ title: `Monitoring ${action === "stop" ? "stopped" : `${action}d`}`, tone: "success" });
    } catch (caught) {
      toast({
        title: "Monitoring update failed",
        message: caught instanceof Error ? caught.message : "Unknown error",
        tone: "error",
      });
    } finally {
      setBusy(null);
    }
  }

  if (isLoading) return <PageSkeleton />;
  if (error || !journey) {
    return (
      <ErrorState
        title="Journey not found"
        message={
          error instanceof Error
            ? error.message
            : "This journey may have been deleted or belongs to another user."
        }
        onRetry={() => mutate()}
      />
    );
  }

  const style = riskStyle(journey.worst_risk);
  const riskyConnections = journey.connections.filter(
    (connection) => connection.risk_level === "high_risk" || connection.risk_level === "missed",
  );
  const alternativeCount = journey.connections.reduce(
    (count, connection) => count + connection.alternatives.length,
    0,
  );
  const firstLeg = journey.legs[0];
  const dataKind = legsDataSource(journey.legs);
  const delayLabel = journeyDelayLabel(journey);

  return (
    <div className="space-y-6">
      <div>
        <Link
          href="/journeys"
          className="inline-flex items-center gap-1.5 text-[11px] font-semibold text-ink-400 transition-colors hover:text-ink-800"
        >
          <ArrowLeft className="h-3.5 w-3.5" /> All journeys
        </Link>
        <div className="mt-3 flex flex-wrap items-start justify-between gap-4">
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <Badge
                tone={
                  dataKind === "live" ? "signal" : dataKind === "simulated" ? "amber" : "neutral"
                }
              >
                {dataSourceLabel(dataKind)}
              </Badge>
              <Badge tone={journey.status === "active" ? "signal" : "outline"}>
                {journey.status}
              </Badge>
              {journey.monitoring_state ? (
                <Badge
                  tone={
                    journey.monitoring_state === "disrupted"
                      ? "amber"
                      : journey.monitoring_state === "active"
                        ? "signal"
                        : "outline"
                  }
                >
                  monitoring: {journey.monitoring_state.replace("_", " ")}
                </Badge>
              ) : null}
              <span className="font-mono text-[10px] uppercase tracking-[0.12em] text-ink-400">
                {journey.route_label} · {formatDateLong(journey.travel_date)}
              </span>
            </div>
            <h1 className="mt-3 text-balance text-[clamp(1.8rem,3.4vw,2.7rem)] font-semibold leading-[1.02] tracking-[-0.05em] text-ink-900">
              {journey.name}
            </h1>
            <p className="mt-2 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-ink-500">
              <span className="inline-flex items-center gap-1.5">
                <TrainFront className="h-3.5 w-3.5" /> {journey.leg_count} train
                {journey.leg_count === 1 ? "" : "s"}
              </span>
              <span className="inline-flex items-center gap-1.5">
                <GitBranch className="h-3.5 w-3.5" /> {journey.connection_count} connection
                {journey.connection_count === 1 ? "" : "s"}
              </span>
              <span className="inline-flex items-center gap-1.5">
                <Clock3 className="h-3.5 w-3.5" /> {delayLabel}
              </span>
              {journey.last_refreshed_at ? (
                <span className="font-mono text-[10px] text-ink-400">
                  analyzed <FreshnessFrom timestamp={journey.last_refreshed_at} />
                </span>
              ) : null}
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <Button
              variant="secondary"
              size="sm"
              loading={busy === "refresh"}
              onClick={refresh}
              icon={<RefreshCw className="h-3.5 w-3.5" />}
            >
              Refresh
            </Button>
            {journey.monitoring_state === "not_monitored" || !journey.monitoring_state ? (
              <Button
                variant="secondary"
                size="sm"
                loading={busy === "monitor:activate"}
                onClick={() => updateMonitoring("activate")}
              >
                Activate monitoring
              </Button>
            ) : journey.monitoring_state === "paused" ? (
              <>
                <Button
                  variant="secondary"
                  size="sm"
                  loading={busy === "monitor:resume"}
                  onClick={() => updateMonitoring("resume")}
                >
                  Resume
                </Button>
                <Button
                  variant="ghost"
                  size="sm"
                  loading={busy === "monitor:stop"}
                  onClick={() => updateMonitoring("stop")}
                >
                  Stop
                </Button>
              </>
            ) : journey.monitoring_state === "active" ||
              journey.monitoring_state === "disrupted" ? (
              <>
                <Button
                  variant="secondary"
                  size="sm"
                  loading={busy === "monitor:pause"}
                  onClick={() => updateMonitoring("pause")}
                >
                  Pause
                </Button>
                <Button
                  variant="ghost"
                  size="sm"
                  loading={busy === "monitor:stop"}
                  onClick={() => updateMonitoring("stop")}
                >
                  Stop
                </Button>
              </>
            ) : null}
            <Link
              href={`/journeys/${journey.id}/boarding`}
              className={buttonClass("secondary", "sm")}
            >
              <TrainFront className="h-3.5 w-3.5" /> Smart boarding
            </Link>
            <Link href={`/journeys/${journey.id}/risk`} className={buttonClass("primary", "sm")}>
              <ShieldCheck className="h-3.5 w-3.5" /> Full risk view
            </Link>
            <div className="relative" ref={menuContainerRef}>
              <button
                ref={menuButtonRef}
                type="button"
                onClick={() => setMenuOpen((open) => !open)}
                className="flex h-9 w-9 items-center justify-center rounded-full border border-ink-900/10 bg-white text-ink-500 hover:text-ink-900"
                aria-label="Journey actions"
                aria-haspopup="menu"
                aria-controls="journey-actions-menu"
                aria-expanded={menuOpen}
              >
                <MoreHorizontal className="h-4 w-4" />
              </button>
              {menuOpen ? (
                <div
                  ref={menuRef}
                  id="journey-actions-menu"
                  role="menu"
                  aria-label="Journey actions"
                  className="absolute right-0 top-11 z-20 w-48 rounded-2xl border border-ink-900/10 bg-white p-1.5 shadow-xl"
                >
                  {["active", "completed", "cancelled"].map((status) => (
                    <button
                      key={status}
                      type="button"
                      role="menuitem"
                      disabled={status === journey.status || busy === "status"}
                      onClick={() => {
                        setMenuOpen(false);
                        menuButtonRef.current?.focus();
                        updateStatus(status);
                      }}
                      className="flex w-full items-center gap-2 rounded-xl px-3 py-2 text-left text-xs capitalize text-ink-600 hover:bg-mist-100 disabled:opacity-40"
                    >
                      {status === journey.status ? (
                        <Check className="h-3.5 w-3.5 text-signal-600" />
                      ) : (
                        <span className="h-3.5 w-3.5" />
                      )}
                      Mark {status}
                    </button>
                  ))}
                  <div className="my-1 border-t border-ink-900/[0.06]" />
                  <button
                    type="button"
                    role="menuitem"
                    onClick={() => {
                      setMenuOpen(false);
                      menuButtonRef.current?.focus();
                      remove();
                    }}
                    className="flex w-full items-center gap-2 rounded-xl px-3 py-2 text-left text-xs text-[#b02446] hover:bg-[#fdeaef]"
                  >
                    <Trash2 className="h-3.5 w-3.5" /> Delete journey
                  </button>
                </div>
              ) : null}
            </div>
          </div>
        </div>
      </div>

      <DataSourceBanner
        isLive={dataKind === "live"}
        source={
          dataKind === "mixed" ? "mixed" : (firstLeg?.data_source ?? "simulated")
        }
      />

      <CompanionPanel journeyId={journey.id} onChanged={revalidateAll} />
      <TravelStrip trip={journey} detail={journey}/>
      <div className="grid grid-cols-1 gap-5 xl:grid-cols-[1.55fr_1fr]">
        <div className="min-w-0 space-y-5">
          <RescuePanel journeyId={journey.id} journey={journey} onChanged={revalidateAll} />
          <div className="advanced-only overflow-hidden rounded-[1.5rem] border border-ink-900/[0.08] bg-white">
            <div className={cn("h-1 w-full", style.bar)} />
            <div className="p-5 sm:p-6">
              <div className="flex flex-wrap items-start justify-between gap-4">
                <div className="flex min-w-0 flex-wrap items-end gap-3">
                  <div className="min-w-0">
                    <p className="font-mono text-[9px] uppercase tracking-[0.16em] text-ink-400">
                      Departure
                    </p>
                    <p className="font-mono text-4xl font-semibold tabular-nums tracking-[-0.06em] text-ink-900">
                      {formatTime(journey.departure_time)}
                    </p>
                    <p className="mt-0.5 text-[11px] text-ink-400">
                      {firstLeg?.from_station.name ?? "Origin"}
                    </p>
                  </div>
                  <span className="mb-2 text-ink-200">→</span>
                  <div className="min-w-0">
                    <p className="font-mono text-[9px] uppercase tracking-[0.16em] text-ink-400">
                      Arrival
                    </p>
                    <p className="font-mono text-4xl font-semibold tabular-nums tracking-[-0.06em] text-ink-400">
                      {formatTime(journey.arrival_time)}
                    </p>
                    <p className="mt-0.5 text-[11px] text-ink-400">
                      {journey.legs.at(-1)?.to_station.name ?? "Destination"}
                    </p>
                  </div>
                </div>
                <div className="min-w-0 text-left sm:text-right">
                  <RiskBadge level={journey.worst_risk} score={journey.worst_risk_score} size="lg" />
                  <p className="mt-2 max-w-[220px] text-[11px] leading-relaxed text-ink-400">
                    {style.description}
                  </p>
                </div>
              </div>

              <div className="mt-5">
                <RiskMeter
                  level={journey.worst_risk}
                  score={journey.worst_risk_score}
                  label="Worst connection risk"
                />
              </div>

              <div className="mt-5 grid grid-cols-2 gap-2 sm:grid-cols-4">
                {[
                  [
                    "Duration",
                    formatDuration(
                      journey.departure_time && journey.arrival_time
                        ? (new Date(journey.arrival_time).getTime() -
                            new Date(journey.departure_time).getTime()) /
                            60000
                        : null,
                    ),
                  ],
                  ["Trains", String(journey.leg_count)],
                  ["Connections", String(journey.connection_count)],
                  ["Alternatives", String(alternativeCount)],
                ].map(([label, value]) => (
                  <div key={label} className="rounded-xl bg-mist-50 px-3 py-2">
                    <p className="font-mono text-[9px] uppercase tracking-[0.14em] text-ink-400">
                      {label}
                    </p>
                    <p className="mt-0.5 font-mono text-sm font-semibold text-ink-900">{value}</p>
                  </div>
                ))}
              </div>

              {journey.notes ? (
                <p className="mt-4 rounded-xl border border-ink-900/[0.06] bg-mist-50 px-3.5 py-2.5 text-xs leading-relaxed text-ink-500">
                  {journey.notes}
                </p>
              ) : null}
            </div>
          </div>

          <Card className="p-5 sm:p-6">
            <CardHeader
              eyebrow="Itinerary"
              title="Legs & transfers"
              subtitle="Scheduled and estimated times in IST. Platforms use provider timetable data; missing values show as unknown."
              action={<Badge tone="outline">{journey.legs.length} legs</Badge>}
            />
            <div className="mt-5">
              <LegTimeline legs={journey.legs} />
            </div>
          </Card>

          <div>
            <div className="mb-3 flex flex-wrap items-center justify-between gap-3">
              <div>
                <h2 className="text-sm font-semibold tracking-[-0.02em] text-ink-900">
                  Connection analysis
                </h2>
                <p className="mt-0.5 text-[11px] text-ink-400">
                  Deterministic risk for each transfer point.
                </p>
              </div>
              {journey.connections.length ? (
                <Link
                  href={`/journeys/${journey.id}/risk`}
                  className="inline-flex items-center gap-1 text-[11px] font-semibold text-signal-700 hover:text-signal-600"
                >
                  Open risk dashboard <ArrowRight className="h-3 w-3" />
                </Link>
              ) : null}
            </div>

            {journey.connections.length ? (
              <div className="space-y-3">
                {journey.connections.map((connection) => (
                  <ConnectionCard
                    key={connection.id}
                    analysis={connection}
                    journeyId={journey.id}
                    defaultOpen={journey.connections.length === 1}
                  />
                ))}
              </div>
            ) : (
              <EmptyState
                icon={<ShieldCheck className="h-5 w-5" />}
                title="No transfers on this journey"
                description="This is a single-train itinerary, so there is no connection risk to calculate. Fog Mode still tracks the train's running status."
              />
            )}
          </div>

          {alternativeCount > 0 ? (
            <Card className="p-5 sm:p-6">
              <CardHeader
                eyebrow="Recovery"
                title="Feasible alternatives"
                subtitle="Provider-sourced services that remain catchable if the connection fails."
                action={
                  <Link
                    href="/alternatives"
                    className="inline-flex items-center gap-1 text-[11px] font-semibold text-signal-700 hover:text-signal-600"
                  >
                    All alternatives <ArrowRight className="h-3 w-3" />
                  </Link>
                }
              />
              <div className="mt-4 space-y-2">
                {riskyConnections.flatMap((connection) =>
                  connection.alternatives.slice(0, 3).map((alternative) => (
                    <div
                      key={alternative.id}
                      className="flex flex-wrap items-center gap-3 rounded-xl border border-signal-200 bg-signal-50/50 px-3.5 py-3"
                    >
                      <span className="flex h-8 w-8 items-center justify-center rounded-lg bg-white text-signal-700">
                        <TrainFront className="h-4 w-4" />
                      </span>
                      <div className="min-w-0">
                        <p className="text-xs font-semibold text-ink-900">
                          {alternative.train.number} · {alternative.train.name}
                        </p>
                        <p className="font-mono text-[10px] text-ink-500">
                          {alternative.from_station.code}{" "}
                          {formatTime(alternative.scheduled_departure)} →{" "}
                          {alternative.to_station.code}{" "}
                          {formatTime(alternative.scheduled_arrival)}
                        </p>
                      </div>
                      <div className="ml-auto text-right">
                        <p className="font-mono text-[10px] text-signal-700">
                          {alternative.transfer_buffer_minutes !== null
                            ? `${Math.round(alternative.transfer_buffer_minutes)} min buffer`
                            : "buffer unknown"}
                        </p>
                        <p className="font-mono text-[9px] uppercase tracking-[0.1em] text-ink-400">
                          rank {alternative.rank} · {alternative.feasibility}
                        </p>
                      </div>
                    </div>
                  )),
                )}
              </div>
            </Card>
          ) : null}
        </div>

        <aside className="min-w-0 space-y-4">
          <JourneyProfileCard journey={journey} onChanged={revalidateAll} />
          <Card className="p-5">
            <h2 className="flex items-center gap-2 text-sm font-semibold text-ink-900">
              <ShieldCheck className="h-4 w-4 text-signal-600" /> Recommendation
            </h2>
            <p className="mt-2 text-[13px] leading-relaxed text-ink-600">
              {journey.connections[0]?.recommended_action ??
                (journey.worst_risk === "unknown"
                  ? "Train status is unavailable or unverified. Refresh when provider data is available."
                  : "No transfer risk on this journey. Keep an eye on departure status.")}
            </p>
            <div className="mt-4 flex items-center justify-between gap-2 rounded-xl bg-mist-50 px-3 py-2.5">
              <span className="text-[11px] text-ink-400">Provider data</span>
              <span className="text-right font-mono text-[10px] font-medium uppercase tracking-[0.1em] text-[#8a5a00]">
                {dataSourceProviderLabel(dataKind)}
              </span>
            </div>
            {riskyConnections.length ? (
              <Link href="/alternatives" className={buttonClass("signal", "sm", "mt-4 w-full")}>
                <GitBranch className="h-3.5 w-3.5" /> Find alternatives
              </Link>
            ) : null}
          </Card>

          <Card className="p-5">
            <div className="flex items-center justify-between">
              <h2 className="flex items-center gap-2 text-sm font-semibold text-ink-900">
                <FlaskConical className="h-4 w-4 text-[#8a5a00]" /> Demo controls
              </h2>
              <Badge tone="amber">local only</Badge>
            </div>
            <p className="mt-1.5 text-[11px] leading-relaxed text-ink-400">
              Inject a simulated delay for {firstLeg?.train.number ?? "the first train"} and watch
              the analysis recompute.
            </p>
            <div className="mt-3 grid grid-cols-2 gap-2">
              {[15, 45, 75, 95].map((minutes) => (
                <Button
                  key={minutes}
                  variant="secondary"
                  size="sm"
                  loading={busy === `simulate-${minutes}`}
                  onClick={() => simulate(minutes)}
                  disabled={Boolean(busy)}
                >
                  +{minutes} min
                </Button>
              ))}
            </div>
            <Button
              variant="ghost"
              size="sm"
              className="mt-2 w-full"
              loading={busy === "simulate-0"}
              onClick={() => simulate(0)}
              disabled={Boolean(busy)}
            >
              Reset to on time
            </Button>
            <Link
              href="/demo"
              className="mt-3 flex items-center justify-center gap-1.5 text-[11px] font-semibold text-ink-500 hover:text-ink-900"
            >
              Open full demo lab <ArrowRight className="h-3 w-3" />
            </Link>
          </Card>

          <Card className="p-5">
            <h2 className="text-sm font-semibold text-ink-900">Journey details</h2>
            <dl className="mt-3 space-y-2.5 text-xs">
              <Detail label="Travel date" value={formatDateLong(journey.travel_date)} />
              <Detail label="Status" value={journey.status} capitalize />
              <Detail
                label="Created"
                value={<FreshnessFrom timestamp={journey.created_at} />}
              />
              <Detail
                label="Last analysis"
                value={
                  journey.last_refreshed_at ? (
                    <FreshnessFrom timestamp={journey.last_refreshed_at} />
                  ) : (
                    "Not analyzed"
                  )
                }
              />
              <Detail
                label="Last monitored"
                value={
                  journey.last_monitored_at ? (
                    <FreshnessFrom timestamp={journey.last_monitored_at} />
                  ) : (
                    "Not monitored yet"
                  )
                }
              />
              <Detail label="Current delay" value={delayLabel} />
            </dl>
          </Card>

          {journey.connections.length || dataKind !== "live" ? (
            <div
              className={cn(
                "rounded-2xl border p-4",
                dataKind === "live"
                  ? "border-signal-200 bg-signal-50"
                  : "border-[#ead9a8] bg-[#fdf7e7]",
              )}
            >
              <p
                className={cn(
                  "flex items-center gap-2 text-[11px] font-semibold",
                  dataKind === "live" ? "text-signal-700" : "text-[#8a5a00]",
                )}
              >
                {dataKind === "live" ? (
                  <ShieldCheck className="h-3.5 w-3.5" />
                ) : (
                  <TriangleAlert className="h-3.5 w-3.5" />
                )}
                {dataKind === "live" ? "Verify before travel" : "Not for real travel"}
              </p>
              <p
                className={cn(
                  "mt-1.5 text-[10px] leading-relaxed",
                  dataKind === "live" ? "text-signal-700/80" : "text-[#8a5a00]/75",
                )}
              >
                {dataKind === "simulated"
                  ? "All services, delays and platforms are simulated. Always confirm connections on official railway displays."
                  : dataKind === "mixed"
                    ? "This journey mixes simulated and live provider data. Check each leg's source and confirm on official displays."
                    : "Live provider data can be delayed or incomplete. Always confirm platforms, timings and delays on official railway displays."}
              </p>
            </div>
          ) : null}

          <div className="flex items-center justify-center gap-1.5 font-mono text-[9px] uppercase tracking-[0.12em] text-ink-300">
            <MapPin className="h-3 w-3" /> {journey.route_label}
          </div>
        </aside>
      </div>

    </div>
  );
}

function Detail({
  label,
  value,
  capitalize = false,
}: {
  label: string;
  value: React.ReactNode;
  capitalize?: boolean;
}) {
  return (
    <div className="flex items-center justify-between gap-3">
      <dt className="text-ink-400">{label}</dt>
      <dd className={cn("font-mono text-[11px] font-medium text-ink-700", capitalize && "capitalize")}>
        {value}
      </dd>
    </div>
  );
}
