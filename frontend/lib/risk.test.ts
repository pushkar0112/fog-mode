import { describe, expect, it } from "vitest";
import { feasibilityLabel, riskRank, riskStyle, worstRisk } from "@/lib/risk";

describe("risk helpers", () => {
  it("orders severity from missed to safe", () => {
    expect(riskRank("missed")).toBeLessThan(riskRank("high_risk"));
    expect(riskRank("high_risk")).toBeLessThan(riskRank("caution"));
    expect(riskRank("caution")).toBeLessThan(riskRank("safe"));
  });

  it("picks the most severe state", () => {
    expect(worstRisk(["safe", "caution", "high_risk"])).toBe("high_risk");
    expect(worstRisk(["safe", "unknown"])).toBe("unknown");
    expect(worstRisk(["safe", "safe"])).toBe("safe");
    expect(worstRisk([])).toBe("safe");
  });

  it("falls back to the unknown style for unrecognised levels", () => {
    expect(riskStyle("nonsense").label).toBe("Unverified");
    expect(riskStyle(null).label).toBe("Unverified");
    expect(riskStyle("missed").label).toBe("Missed");
  });

  it("labels feasibility values", () => {
    expect(feasibilityLabel("marginal")).toBe("Marginal");
    expect(feasibilityLabel("infeasible")).toBe("Not feasible");
    expect(feasibilityLabel("unknown")).toBe("Unverified");
  });
});
