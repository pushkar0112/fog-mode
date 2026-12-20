import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { CompareConnectionsResponse } from "@/types/api";
import { PassengerComparison } from "@/components/personalisation/passenger-comparison";

const comparison: CompareConnectionsResponse = {
  first_train_number: "FM1001",
  connecting_train_number: "FM2001",
  interchange_station_code: "MAS",
  interchange_station_name: "MGR Chennai Central",
  scheduled_arrival: "2026-12-20T11:30:00+05:30",
  estimated_arrival: "2026-12-20T12:15:00+05:30",
  delay_minutes: 45,
  connecting_departure: "2026-12-20T13:00:00+05:30",
  available_transfer_minutes: 45,
  data_source: "simulated",
  is_live: false,
  data_captured_at: "2026-12-20T06:30:00+00:00",
  formula: {},
  passengers: [
    {
      label: "Passenger A",
      profile_type: "individual",
      walking_requirement_minutes: 12,
      boarding_allowance_minutes: 10,
      safety_buffer_minutes: 8,
      available_transfer_minutes: 45,
      personalised_required_minutes: 30,
      remaining_margin_minutes: 15,
      additional_delay_tolerance_minutes: 15,
      delay_tolerance_before_high_risk_minutes: 10,
      risk_level: "caution",
      risk_score: 47,
      feasibility: "marginal",
      confidence: "high",
      reasons: ["Remaining margin: +15 min."],
      recommended_action: "Move promptly to the platform.",
      personalisation: {
        explanation: [
          "Walking requirement 12 min comes from profile 'Passenger A'.",
          "Required time = walking + boarding allowance + safety buffer.",
        ],
      },
      breakdown: {},
      thresholds: {},
    },
    {
      label: "Passenger B",
      profile_type: "heavy_luggage",
      walking_requirement_minutes: 30,
      boarding_allowance_minutes: 10,
      safety_buffer_minutes: 8,
      available_transfer_minutes: 45,
      personalised_required_minutes: 48,
      remaining_margin_minutes: -3,
      additional_delay_tolerance_minutes: 0,
      delay_tolerance_before_high_risk_minutes: 0,
      risk_level: "high_risk",
      risk_score: 81,
      feasibility: "infeasible",
      confidence: "high",
      reasons: ["Remaining margin: -3 min."],
      recommended_action: "Review alternative trains now.",
      personalisation: {
        explanation: ["Walking requirement 30 min comes from profile 'Passenger B'."],
      },
      breakdown: {},
      thresholds: {},
    },
  ],
};

describe("PassengerComparison", () => {
  it("shows the same available time and different personalised outcomes", () => {
    render(<PassengerComparison result={comparison} />);
    expect(screen.getByText("+15 min remaining margin")).toBeInTheDocument();
    expect(screen.getByText("−3 min remaining margin")).toBeInTheDocument();
    expect(screen.getByText("Caution")).toBeInTheDocument();
    expect(screen.getByText("High risk")).toBeInTheDocument();
    expect(screen.getAllByText("45 min").length).toBeGreaterThanOrEqual(3);
    expect(screen.getByText(/12 min walking \+ 10 min boarding \+ 8 min safety/)).toBeInTheDocument();
    expect(screen.getByText(/30 min walking \+ 10 min boarding \+ 8 min safety/)).toBeInTheDocument();
    expect(screen.getByText(/Can absorb 15 min more incoming delay/)).toBeInTheDocument();
    expect(screen.getByText(/No extra delay can be absorbed/)).toBeInTheDocument();
    expect(screen.getByText(/12 min comes from profile 'Passenger A'/)).toBeInTheDocument();
  });
});
