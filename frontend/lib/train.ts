import type { JourneyLeg, JourneySummary, TrainOption } from "@/types/api";
import { formatSignedMinutes } from "@/lib/format";

export type DataSourceKind = "simulated" | "live" | "mixed" | "unknown";
export type StatusTone = "signal" | "amber" | "critical" | "neutral" | "outline";

export function legsDataSource(legs: JourneyLeg[] | undefined | null): DataSourceKind {
  if (!legs || legs.length === 0) return "unknown";
  const liveCount = legs.filter((leg) => leg.is_live).length;
  if (liveCount === 0) return "simulated";
  if (liveCount === legs.length) return "live";
  return "mixed";
}

export function dataSourceLabel(kind: DataSourceKind): string {
  if (kind === "live") return "Live";
  if (kind === "mixed") return "Mixed";
  if (kind === "unknown") return "Unknown";
  return "Simulated";
}

export function dataSourceProviderLabel(kind: DataSourceKind): string {
  if (kind === "live") return "live provider";
  if (kind === "mixed") return "mixed provider and simulated data";
  return "simulated provider";
}

/**
 * Human status for a leg. UNKNOWN, stale, and cancelled observations are never
 * collapsed into "On time".
 */
export function legStatus(leg: JourneyLeg): { label: string; tone: StatusTone } {
  if (leg.status === "cancelled") {
    return { label: "Cancelled", tone: "critical" };
  }
  if (leg.is_stale) {
    return { label: "Stale", tone: "neutral" };
  }
  if (leg.status === "unknown" || leg.delay_minutes === null) {
    return { label: "Unverified", tone: "neutral" };
  }
  if (leg.status === "delayed" && leg.delay_minutes === 0) {
    return { label: "Delayed", tone: "amber" };
  }
  if (leg.delay_minutes > 0) {
    return { label: formatSignedMinutes(leg.delay_minutes), tone: "amber" };
  }
  if (leg.status === "on_time") {
    return { label: "On time", tone: "signal" };
  }
  return { label: "Unverified", tone: "neutral" };
}

export function hasKnownDelay(leg: JourneyLeg): boolean {
  return (
    leg.status !== "cancelled" &&
    leg.status !== "unknown" &&
    leg.delay_minutes !== null &&
    !leg.is_stale
  );
}

export function isConnectionImpossible(option: TrainOption, first: Pick<TrainOption, "arrival">): boolean {
  const gap = (Date.parse(option.departure) - Date.parse(first.arrival)) / 60000;
  return !Number.isFinite(gap) || gap <= 0 || gap < (option.transfer?.required ?? 0);
}

export function journeyDelayLabel(journey: JourneySummary): string {
  const legs = journey.legs ?? [];
  if (journey.status === "cancelled" || legs.some((leg) => leg.status === "cancelled")) {
    return "Cancelled leg";
  }
  const delay = journey.delay_minutes;
  if (delay !== null && delay !== undefined && delay > 0) {
    return `${formatSignedMinutes(delay)} delay`;
  }
  if (legs.some((leg) => !hasKnownDelay(leg))) {
    return "Status unverified";
  }
  if (delay === null || delay === undefined) {
    return "Delay unknown";
  }
  return "On time";
}
