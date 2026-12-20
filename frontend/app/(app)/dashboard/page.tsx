"use client";

import type { JourneySummary } from "@/types/api";
import { TravelStrip } from "@/components/journeys/travel-strip";
import Link from "next/link";
import useSWR from "swr";
import {
  ArrowRight,
  ArrowUpRight,
  Bell,
  CalendarClock,
  CircleAlert,
  Compass,
  FlaskConical,
  GitBranch,
  Plus,
  Route,
  ShieldCheck,
  TrainFront,
} from "lucide-react";
import { api } from "@/services/api";
import { cn } from "@/lib/cn";
import { formatDate, formatTime, pluralize, relativeTime } from "@/lib/format";
import {
  dataSourceLabel,
  journeyDelayLabel,
  legStatus,
  legsDataSource,
} from "@/lib/train";
import { RiskBadge } from "@/components/risk/risk-badge";
import { DataSourceBanner, ProviderStatus } from "@/components/risk/data-source";
import { JourneyCard } from "@/components/journeys/journey-card";
import { NotificationSummary } from "@/components/notifications/notification-row";
import { StatTile } from "@/components/ui/stat";
import { Card, CardHeader, EmptyState, SectionHeading } from "@/components/ui/card";
import { buttonClass } from "@/components/ui/button";
import { ErrorState, PageSkeleton } from "@/components/ui/skeleton";
import { Badge } from "@/components/ui/badge";
import { FreshnessFrom } from "@/components/ui/relative-time";
import { worstRisk } from "@/lib/risk";

export default function DashboardPage() {
  const { data, error, isLoading, mutate } = useSWR("/dashboard/summary", api.dashboard);

  if (isLoading) return <PageSkeleton />;
  if (error || !data) {
    return (
      <ErrorState
        title="Dashboard unavailable"
        message={
          error instanceof Error
            ? error.message
            : "The dashboard could not be loaded. Confirm the backend is running."
        }
        onRetry={() => mutate()}
      />
    );
  }

  const journeyRisks = data.active_journeys.map((journey) => journey.worst_risk);
  const overall = journeyRisks.length ? worstRisk(journeyRisks) : "unknown";
  const nextJourney = data.next_departure
    ? data.active_journeys.find((journey) => journey.id === data.next_departure?.journey_id)
    : undefined;
  const attentionJourney = data.active_journeys.find((journey) => journey.worst_risk === "missed")
    ?? data.active_journeys.find((journey) => journey.worst_risk === "high_risk");
  const heroJourney = attentionJourney ?? nextJourney;
  const nextLeg = nextJourney?.legs[0];
  const nextStatus = nextLeg ? legStatus(nextLeg) : null;
  const nextDelay = nextJourney ? journeyDelayLabel(nextJourney) : null;
  const nextSource = nextJourney
    ? dataSourceLabel(legsDataSource(nextJourney.legs))
    : data.provider.is_live
      ? "Live"
      : "Simulated";
  const monitoringActive = data.active_journeys.filter(
    (journey) => journey.monitoring_state === "active" || journey.monitoring_state === "disrupted",
  ).length;
  const monitoringInactive = data.active_journeys.length - monitoringActive;
  const lastMonitoringUpdate =
    data.active_journeys
      .map((journey) => journey.last_monitored_at)
      .filter((value): value is string => Boolean(value))
      .sort()
      .at(-1) ?? null;
  const atRisk =
    data.counts.caution + data.counts.high_risk + data.counts.missed + data.counts.unknown;
  const hour = new Date().getHours();
  const greeting = hour < 12 ? "Good morning" : hour < 17 ? "Good afternoon" : "Good evening";
  const firstName = data.user.name.split(" ")[0];

  return (
    <div className="space-y-6">
      <SectionHeading
        eyebrow="Your travel day"
        title={`${greeting}, ${firstName}.`}
        description="Check your next transfer and see which journeys need attention."
        action={
          <Link href="/planner" className={buttonClass("secondary", "sm") + " lg:hidden"}>
            <Compass className="h-3.5 w-3.5" /> Plan a journey
          </Link>
        }
      />

      <DataSourceBanner isLive={data.provider.is_live} source={data.provider.data_source} />

      {heroJourney && <DashboardJourney trip={heroJourney}/>}
      <div className="advanced-only grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        <StatTile
          label="Highest risk"
          value={<RiskBadge level={overall} size="lg" className="mt-1" />}
          hint={
            journeyRisks.length
              ? `Across ${pluralize(journeyRisks.length, "active journey")}`
              : "No journeys to score yet"
          }
          icon={<ShieldCheck className="h-3.5 w-3.5" />}
          tone={
            overall === "safe"
              ? "signal"
              : overall === "caution" || overall === "unknown"
                ? "warning"
                : "critical"
          }
          className="sm:col-span-2 xl:col-span-1"
        />
        <StatTile
          label="Connections at attention"
          value={atRisk}
          hint={`${data.counts.high_risk} high risk · ${data.counts.missed} missed · ${data.counts.caution} caution`}
          icon={<CircleAlert className="h-3.5 w-3.5" />}
          tone={atRisk > 0 ? "warning" : "signal"}
        />
        <StatTile
          label="Unread alerts"
          value={data.unread_notifications}
          hint={data.unread_notifications ? "New changes since your last visit" : "Notification centre is clear"}
          icon={<Bell className="h-3.5 w-3.5" />}
          tone={data.unread_notifications ? "critical" : "muted"}
        />
        <StatTile
          label="Active journeys"
          value={data.active_journeys.length}
          hint={
            data.next_departure
              ? `Next: ${data.next_departure.train_number} at ${formatTime(data.next_departure.departure)}`
              : "Nothing scheduled ahead"
          }
          icon={<Route className="h-3.5 w-3.5" />}
        />
      </div>

      <div className="grid gap-5 xl:grid-cols-[1.6fr_1fr]">
        <div className="space-y-5">
          {data.next_departure ? (
            <div className="advanced-only relative overflow-hidden rounded-[1.5rem] bg-ink-950 p-6 text-white sm:p-7">
              <div className="fog-layer pointer-events-none absolute inset-0 opacity-10" />
              <div className="relative">
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <p className="flex items-center gap-2 font-mono text-[10px] uppercase tracking-[0.18em] text-white/40">
                    <CalendarClock className="h-3.5 w-3.5" /> Next departure
                  </p>
                  <span className="rounded-full border border-white/15 px-2.5 py-0.5 font-mono text-[9px] uppercase tracking-[0.14em] text-white/50">
                    {nextSource}
                  </span>
                </div>
                <div className="mt-5 flex flex-wrap items-end justify-between gap-5">
                  <div>
                    <p className="font-mono text-[11px] text-signal-300">
                      {data.next_departure.train_number} · {data.next_departure.train_name}
                    </p>
                    <h3 className="mt-1.5 text-2xl font-semibold tracking-[-0.04em]">
                      {data.next_departure.station_name}
                    </h3>
                    <p className="mt-1 text-xs text-white/45">
                      {data.next_departure.journey_name} · {data.next_departure.station_code}
                    </p>
                    {nextStatus ? (
                      <p className="mt-1.5 flex flex-wrap items-center gap-x-2 gap-y-0.5 text-[11px] text-white/60">
                        <span>
                          First train status:{" "}
                          {nextStatus.label.startsWith("+") ? "Delayed" : nextStatus.label}
                        </span>
                        {nextDelay ? <span>· {nextDelay}</span> : null}
                        {nextJourney?.monitoring_state ? (
                          <span>· monitoring {nextJourney.monitoring_state.replace("_", " ")}</span>
                        ) : null}
                      </p>
                    ) : null}
                  </div>
                  <div className="text-right">
                    <p className="font-mono text-4xl font-semibold tabular-nums tracking-[-0.05em]">
                      {formatTime(data.next_departure.departure)}
                    </p>
                    <p className="mt-1 font-mono text-[10px] uppercase tracking-[0.12em] text-white/35">
                      {formatDate(data.next_departure.departure)}
                    </p>
                  </div>
                </div>
                <div className="mt-6 flex flex-wrap items-center justify-between gap-3 border-t border-white/10 pt-4">
                  <div className="flex flex-wrap gap-2">
                    {[
                      ["Safe", data.counts.safe],
                      ["Caution", data.counts.caution],
                      ["High risk", data.counts.high_risk],
                      ["Missed", data.counts.missed],
                      ["Unverified", data.counts.unknown],
                    ].map(([label, count]) => (
                      <span
                        key={String(label)}
                        className="rounded-full border border-white/10 bg-white/[0.04] px-2.5 py-1 font-mono text-[9px] uppercase tracking-[0.1em] text-white/55"
                      >
                        {label} <span className="text-white">{count}</span>
                      </span>
                    ))}
                  </div>
                  <Link
                    href={`/journeys/${data.next_departure.journey_id}`}
                    className="inline-flex items-center gap-1.5 text-xs font-semibold text-signal-300 hover:text-signal-200"
                  >
                    Open journey <ArrowRight className="h-3.5 w-3.5" />
                  </Link>
                </div>
              </div>
            </div>
          ) : (
            <EmptyState
              icon={<TrainFront className="h-5 w-5" />}
              title="No upcoming departures"
              description="Create a journey with one or two connecting trains to start monitoring connection risk."
              action={
                <Link href="/planner" className={buttonClass("primary", "sm")}>
                  <Plus className="h-3.5 w-3.5" /> Plan a journey
                </Link>
              }
            />
          )}

          <div>
            <div className="mb-3 flex items-center justify-between">
              <h2 className="text-sm font-semibold tracking-[-0.02em] text-ink-900">
                Active journeys
              </h2>
              <Link
                href="/journeys"
                className="inline-flex items-center gap-1 text-[11px] font-semibold text-ink-400 hover:text-ink-800"
              >
                View all <ArrowRight className="h-3 w-3" />
              </Link>
            </div>
            {data.active_journeys.length ? (
              <div className="grid gap-3 sm:grid-cols-2">
                {data.active_journeys.slice(0, 4).map((journey) => (
                  <JourneyCard key={journey.id} journey={journey} />
                ))}
              </div>
            ) : (
              <EmptyState
                icon={<Route className="h-5 w-5" />}
                title="No active journeys"
                description="Demo scenarios live in the demo lab. Add your own route to see live analysis."
                action={
                  <Link href="/demo" className={buttonClass("secondary", "sm")}>
                    <FlaskConical className="h-3.5 w-3.5" /> Open demo lab
                  </Link>
                }
              />
            )}
          </div>

          <Card className="p-5 sm:p-6">
            <CardHeader
              eyebrow="Recommended actions"
              title="What to do next"
              subtitle="Derived from the highest-severity connection on each journey."
              action={<Badge tone="outline">{data.recommended_actions.length} action(s)</Badge>}
            />
            <div className="mt-4 space-y-2">
              {data.recommended_actions.length ? (
                data.recommended_actions.map((action, index) => (
                  <div
                    key={index}
                    className="flex items-start gap-3 rounded-xl border border-ink-900/[0.07] bg-mist-50 px-3.5 py-3"
                  >
                    <span className="mt-0.5 flex h-5 w-5 shrink-0 items-center justify-center rounded-full bg-ink-900 font-mono text-[9px] text-white">
                      {index + 1}
                    </span>
                    <p className="text-[13px] leading-relaxed text-ink-600">{action}</p>
                  </div>
                ))
              ) : (
                <div className="flex items-center gap-2.5 rounded-xl border border-signal-200 bg-signal-50 px-4 py-3 text-xs text-signal-700">
                  <ShieldCheck className="h-4 w-4" />
                  No action needed. All monitored connections are currently safe.
                </div>
              )}
            </div>
          </Card>
        </div>

        <div className="space-y-5">
          <Card className="overflow-hidden">
            <div className="flex items-center justify-between border-b border-ink-900/[0.07] p-4">
              <h2 className="text-sm font-semibold text-ink-900">Recent notifications</h2>
              <Link
                href="/notifications"
                className="inline-flex items-center gap-1 text-[11px] font-semibold text-ink-400 hover:text-ink-800"
              >
                All <ArrowUpRight className="h-3 w-3" />
              </Link>
            </div>
            <NotificationSummary items={data.recent_notifications} />
            {data.unread_notifications > 0 ? (
              <div className="border-t border-ink-900/[0.06] px-4 py-2.5">
                <Link
                  href="/notifications"
                  className="text-[11px] font-semibold text-signal-700 hover:text-signal-600"
                >
                  {data.unread_notifications} unread alert
                  {data.unread_notifications === 1 ? "" : "s"} — review now
                </Link>
              </div>
            ) : null}
          </Card>

          <Card className="p-4">
            <div className="mb-3 flex items-center justify-between">
              <h2 className="text-sm font-semibold text-ink-900">Data provider</h2>
              <Badge tone={data.provider.is_live ? "signal" : "amber"}>
                {data.provider.is_live ? "live" : "mock"}
              </Badge>
            </div>
            <ProviderStatus provider={data.provider} className="border-0 bg-mist-50 p-3" />
            <p className="mt-3 text-[11px] leading-relaxed text-ink-400">
              {data.provider.notes ??
                "Local simulation provider. Replace it behind the adapter for live data."}
            </p>
            <dl className="mt-3 grid grid-cols-2 gap-2 border-t border-ink-900/[0.06] pt-3 text-[11px]">
              <div>
                <dt className="text-ink-400">Monitoring active</dt>
                <dd className="mt-0.5 font-mono font-semibold text-ink-800">
                  {monitoringActive}
                </dd>
              </div>
              <div>
                <dt className="text-ink-400">Paused or off</dt>
                <dd className="mt-0.5 font-mono font-semibold text-ink-800">
                  {monitoringInactive}
                </dd>
              </div>
              <div className="col-span-2">
                <dt className="text-ink-400">Last successful monitoring update</dt>
                <dd className="mt-0.5 font-mono font-medium text-ink-700">
                  {lastMonitoringUpdate ? (
                    <FreshnessFrom timestamp={lastMonitoringUpdate} />
                  ) : (
                    "No monitored refresh yet"
                  )}
                </dd>
              </div>
            </dl>
          </Card>

          <Card className="p-4">
            <h2 className="text-sm font-semibold text-ink-900">Quick access</h2>
            <div className="mt-3 grid gap-1.5">
              {[
                { href: "/risk", label: "Inspect risk arithmetic", icon: ShieldCheck },
                { href: "/alternatives", label: "Recover a broken connection", icon: GitBranch },
                { href: "/demo", label: "Run a demo scenario", icon: FlaskConical },
              ].map((item) => (
                <Link
                  key={item.href}
                  href={item.href}
                  className={cn(
                    "flex items-center gap-2.5 rounded-xl px-3 py-2.5 text-xs font-medium text-ink-600 transition-colors hover:bg-mist-100 hover:text-ink-900",
                  )}
                >
                  <item.icon className="h-3.5 w-3.5 text-ink-400" />
                  {item.label}
                  <ArrowRight className="ml-auto h-3 w-3 text-ink-300" />
                </Link>
              ))}
            </div>
          </Card>

          <p className="px-1 font-mono text-[9px] uppercase leading-relaxed tracking-[0.12em] text-ink-300">
            Dashboard generated {relativeTime(data.generated_at)} · provider snapshot{" "}
            {relativeTime(data.provider.checked_at)}
          </p>
        </div>
      </div>
    </div>
  );
}

function DashboardJourney({ trip }: { trip: JourneySummary }) {
  const { data: detail } = useSWR(`/journeys/${trip.id}`, () => api.journey(trip.id));
  return <TravelStrip trip={trip} detail={detail} />;
}
