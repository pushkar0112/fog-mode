"use client";

import { useMemo, useState } from "react";
import Link from "next/link";
import useSWR from "swr";
import { FlaskConical, Plus, Route, Search, ShieldAlert } from "lucide-react";
import { api } from "@/services/api";
import { cn } from "@/lib/cn";
import { riskRank } from "@/lib/risk";
import { JourneyCard } from "@/components/journeys/journey-card";
import { SectionHeading, EmptyState } from "@/components/ui/card";
import { buttonClass } from "@/components/ui/button";
import { Input, Select } from "@/components/ui/field";
import { ErrorState, PageSkeleton } from "@/components/ui/skeleton";
import { RiskBadge } from "@/components/risk/risk-badge";
import { DataSourceBanner } from "@/components/risk/data-source";

const FILTERS = ["all", "active", "completed", "cancelled"] as const;

export default function JourneysPage() {
  const { data, error, isLoading, mutate } = useSWR("/journeys?limit=100", () => api.journeys({ limit: 100 }));
  const [filter, setFilter] = useState<(typeof FILTERS)[number]>("all");
  const [query, setQuery] = useState("");
  const [sort, setSort] = useState("risk");

  const journeys = useMemo(() => {
    let items = data?.items ?? [];
    if (filter !== "all") items = items.filter((journey) => journey.status === filter);
    if (query.trim()) {
      const q = query.trim().toLowerCase();
      items = items.filter(
        (journey) =>
          journey.name.toLowerCase().includes(q) ||
          journey.route_label.toLowerCase().includes(q) ||
          journey.legs.some(
            (leg) =>
              leg.train.number.toLowerCase().includes(q) ||
              leg.train.name.toLowerCase().includes(q),
          ),
      );
    }
    return [...items].sort((a, b) => {
      if (sort === "risk") return riskRank(a.worst_risk) - riskRank(b.worst_risk);
      if (sort === "date") return a.travel_date.localeCompare(b.travel_date);
      return a.departure_time && b.departure_time
        ? a.departure_time.localeCompare(b.departure_time)
        : 0;
    });
  }, [data, filter, query, sort]);

  if (isLoading) return <PageSkeleton />;
  if (error || !data) {
    return (
      <ErrorState
        title="Journeys unavailable"
        message={error instanceof Error ? error.message : "Could not load journeys."}
        onRetry={() => mutate()}
      />
    );
  }

  const counts = data.items.reduce<Record<string, number>>((acc, journey) => {
    acc[journey.status] = (acc[journey.status] ?? 0) + 1;
    return acc;
  }, {});

  return (
    <div className="space-y-6">
      <SectionHeading
        eyebrow="Itineraries"
        title="Your journeys"
        description="Every monitored itinerary, its trains and the worst connection risk across the route."
        action={
          <>
            <Link href="/demo" className={buttonClass("secondary", "sm")}>
              <FlaskConical className="h-3.5 w-3.5" /> Demo lab
            </Link>
            <Link href="/planner" className={buttonClass("primary", "sm")}>
              <Plus className="h-3.5 w-3.5" /> New journey
            </Link>
          </>
        }
      />

      <DataSourceBanner compact />

      <div className="grid gap-3 sm:grid-cols-4">
        {[
          { label: "Total", value: data.items.length, tone: "text-ink-900" },
          { label: "Active", value: counts.active ?? 0, tone: "text-signal-700" },
          { label: "Completed", value: counts.completed ?? 0, tone: "text-ink-600" },
          { label: "Cancelled", value: counts.cancelled ?? 0, tone: "text-ink-400" },
        ].map((item) => (
          <div key={item.label} className="rounded-2xl border border-ink-900/[0.08] bg-white/80 px-4 py-3">
            <p className="font-mono text-[9px] uppercase tracking-[0.16em] text-ink-400">
              {item.label}
            </p>
            <p className={cn("mt-1 font-mono text-2xl font-semibold tabular-nums", item.tone)}>
              {item.value}
            </p>
          </div>
        ))}
      </div>

      <div className="flex flex-wrap items-center gap-3">
        <div className="flex rounded-full border border-ink-900/10 bg-white p-1">
          {FILTERS.map((option) => (
            <button
              key={option}
              type="button"
              onClick={() => setFilter(option)}
              aria-pressed={filter === option}
              className={cn(
                "rounded-full px-3.5 py-1.5 text-[11px] font-semibold capitalize transition-colors",
                filter === option ? "bg-ink-900 text-white" : "text-ink-500 hover:text-ink-900",
              )}
            >
              {option}
            </button>
          ))}
        </div>
        <div className="relative min-w-[180px] flex-1 sm:max-w-xs">
          <Search className="pointer-events-none absolute left-3.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-ink-300" />
          <Input
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            placeholder="Search name, route or train"
            className="h-10 pl-9 text-xs"
            aria-label="Search journeys"
          />
        </div>
        <Select
          value={sort}
          onChange={(event) => setSort(event.target.value)}
          className="h-10 w-auto min-w-[150px] text-xs"
          aria-label="Sort journeys"
        >
          <option value="risk">Sort by risk</option>
          <option value="date">Sort by travel date</option>
          <option value="departure">Sort by departure</option>
        </Select>
      </div>

      {journeys.length ? (
        <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">
          {journeys.map((journey) => (
            <JourneyCard key={journey.id} journey={journey} />
          ))}
        </div>
      ) : (
        <EmptyState
          icon={<Route className="h-5 w-5" />}
          title="No journeys match"
          description={
            data.items.length
              ? "Try a different filter or search term."
              : "Plan a connection or load the seeded demo scenarios to get started."
          }
          action={
            <div className="flex flex-wrap justify-center gap-2">
              <Link href="/planner" className={buttonClass("primary", "sm")}>
                Plan a journey
              </Link>
              <Link href="/demo" className={buttonClass("secondary", "sm")}>
                Open demo lab
              </Link>
            </div>
          }
        />
      )}

      <div className="rounded-2xl border border-ink-900/[0.08] bg-white/60 p-5">
        <h2 className="flex items-center gap-2 text-sm font-semibold text-ink-900">
          <ShieldAlert className="h-4 w-4 text-signal-600" /> How journeys are scored
        </h2>
        <p className="mt-2 max-w-3xl text-xs leading-relaxed text-ink-500">
          A journey&apos;s headline risk is the most severe connection analysis in the itinerary.
          Every refresh appends a new analysis snapshot, so the history stays auditable. Single-leg
          journeys have no transfer risk and report Safe with zero connections.
        </p>
        <div className="mt-4 flex flex-wrap gap-2">
          {(["safe", "caution", "high_risk", "missed", "unknown"] as const).map((level) => (
            <RiskBadge key={level} level={level} size="sm" />
          ))}
        </div>
      </div>
    </div>
  );
}
