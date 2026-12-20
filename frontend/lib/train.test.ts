import { describe, expect, it } from "vitest";
import type { JourneyLeg, JourneySummary, TrainOption } from "@/types/api";
import {
  isConnectionImpossible,
  journeyDelayLabel,
  legStatus,
  legsDataSource,
} from "@/lib/train";

function leg(overrides: Partial<JourneyLeg> = {}): JourneyLeg {
  return {
    id: "leg-1",
    sequence: 1,
    train: {
      id: "train-1",
      number: "FM1001",
      name: "Test Express",
      operator: "Fog Rail",
      source_station: { code: "SBC", name: "Bengaluru", city: "Bengaluru" },
      destination_station: { code: "MAS", name: "Chennai", city: "Chennai" },
      runs_on: [0, 1, 2, 3, 4, 5, 6],
      data_source: "simulated",
      is_live: false,
      is_demo: true,
    },
    from_station: { code: "SBC", name: "Bengaluru", city: "Bengaluru" },
    to_station: { code: "MAS", name: "Chennai", city: "Chennai" },
    service_date: "2026-12-18",
    scheduled_departure: "2026-12-18T08:00:00+05:30",
    scheduled_arrival: "2026-12-18T13:00:00+05:30",
    estimated_departure: null,
    estimated_arrival: null,
    delay_minutes: 0,
    status: "on_time",
    platform_from: "1",
    platform_to: "2",
    data_source: "simulated",
    is_live: false,
    data_captured_at: "2026-12-18T07:55:00+05:30",
    confidence: 0.9,
    freshness_seconds: 60,
    is_stale: false,
    note: null,
    ...overrides,
  };
}

function journey(overrides: Partial<JourneySummary> = {}): JourneySummary {
  return {
    id: "journey-1",
    name: "Test journey",
    travel_date: "2026-12-18",
    status: "active",
    monitoring_state: "active",
    last_monitored_at: null,
    created_at: "2026-12-17T00:00:00+00:00",
    updated_at: null,
    leg_count: 1,
    connection_count: 0,
    route_label: "Bengaluru → Chennai",
    departure_time: "2026-12-18T08:00:00+05:30",
    arrival_time: "2026-12-18T13:00:00+05:30",
    delay_minutes: 0,
    worst_risk: "safe",
    worst_risk_score: 0,
    worst_risk_label: "Safe",
    simulated: true,
    legs: [leg()],
    ...overrides,
  };
}

describe("legStatus", () => {
  it("shows known on-time status only when delay data exists", () => {
    expect(legStatus(leg())).toEqual({ label: "On time", tone: "signal" });
  });

  it("never presents UNKNOWN as On time", () => {
    const status = legStatus(leg({ status: "unknown", delay_minutes: null }));
    expect(status.label).toBe("Unverified");
    expect(status.tone).toBe("neutral");
  });

  it("shows stale data as Stale, not On time", () => {
    const status = legStatus(leg({ is_stale: true }));
    expect(status.label).toBe("Stale");
  });

  it("shows cancelled trains as Cancelled even when delay is zero", () => {
    expect(legStatus(leg({ status: "cancelled", delay_minutes: 0 }))).toEqual({
      label: "Cancelled",
      tone: "critical",
    });
  });

  it("shows delayed minutes accurately", () => {
    expect(legStatus(leg({ status: "delayed", delay_minutes: 25 }))).toEqual({
      label: "+25 min",
      tone: "amber",
    });
  });
});

describe("journeyDelayLabel", () => {
  it("does not say On time when leg status is unverified", () => {
    const j = journey({
      delay_minutes: null,
      legs: [leg({ status: "unknown", delay_minutes: null })],
    });
    expect(journeyDelayLabel(j)).toBe("Status unverified");
  });

  it("handles delayed, cancelled and unknown summaries", () => {
    expect(journeyDelayLabel(journey({ delay_minutes: 45 }))).toBe("+45 min delay");
    expect(journeyDelayLabel(journey({ delay_minutes: null }))).toBe("Delay unknown");
    expect(
      journeyDelayLabel(
        journey({ legs: [leg({ status: "cancelled", delay_minutes: null })] }),
      ),
    ).toBe("Cancelled leg");
  });
});

describe("legsDataSource", () => {
  it("distinguishes simulated, live, mixed and unknown legs", () => {
    expect(legsDataSource([leg()])).toBe("simulated");
    expect(legsDataSource([leg({ is_live: true, data_source: "railradar" })])).toBe("live");
    expect(
      legsDataSource([
        leg(),
        leg({ id: "leg-2", is_live: true, data_source: "railradar" }),
      ]),
    ).toBe("mixed");
    expect(legsDataSource([])).toBe("unknown");
  });
});

describe("planner feasibility", () => {
  const option = (departure: string, arrival: string): TrainOption => ({
    train_id: "t",
    train_number: "FM2001",
    train_name: "Connecting Express",
    operator: "Fog Rail",
    from_station: { code: "MAS", name: "Chennai", city: "Chennai" },
    to_station: { code: "BZA", name: "Vijayawada", city: "Vijayawada" },
    service_date: "2026-12-18",
    departure,
    arrival,
    duration_minutes: 360,
    from_platform: null,
    to_platform: null,
    data_source: "simulated",
    is_live: false,
  });

  it("marks trains leaving before the first train arrives as impossible", () => {
    const first = option("2026-12-18T08:00:00+05:30", "2026-12-18T13:00:00+05:30");
    expect(
      isConnectionImpossible(
        option("2026-12-18T12:30:00+05:30", "2026-12-18T18:00:00+05:30"),
        first,
      ),
    ).toBe(true);
    expect(
      isConnectionImpossible(
        option("2026-12-18T14:00:00+05:30", "2026-12-18T20:00:00+05:30"),
        first,
      ),
    ).toBe(false);
  });

  it("requires time for the platform walk, boarding and personal safety buffer", () => {
    const first = { arrival: "2026-12-18T13:00:00+05:30" };
    const train = option("2026-12-18T13:30:00+05:30", "2026-12-18T18:00:00+05:30");
    train.transfer = { walk: 12, boarding: 10, safety: 8, required: 30, source: "platform_matrix" };
    expect(isConnectionImpossible(train, first)).toBe(false);
    expect(isConnectionImpossible(train, { arrival: "2026-12-18T13:01:00+05:30" })).toBe(true);
    expect(isConnectionImpossible({ ...train, transfer: null }, { arrival: train.departure })).toBe(true);
  });
});
