import { describe, expect, it } from "vitest";
import {
  extraDelayToleranceOf,
  formatMinuteValue,
  personalisedRequiredOf,
  profileOriginLabel,
  profileTypeLabel,
  walkingOriginLabel,
  walkingRequirementOf,
} from "@/lib/personalisation";
import { highRiskAnalysis, safeAnalysis } from "@/test/fixtures";

describe("personalisation helpers", () => {
  it("formats labels with readable names", () => {
    expect(profileTypeLabel("family_with_children")).toBe("Family with children");
    expect(profileTypeLabel("custom_type")).toBe("custom_type");
    expect(walkingOriginLabel("profile")).toBe("from profile");
    expect(walkingOriginLabel("provider")).toBe("from provider");
    expect(walkingOriginLabel("system_default")).toBe("system default");
    expect(profileOriginLabel("journey")).toBe("Assigned to this journey");
    expect(profileOriginLabel("default")).toBe("Your default profile");
    expect(profileOriginLabel("none")).toContain("provider estimate");
  });

  it("formats minute values without hiding unknowns", () => {
    expect(formatMinuteValue(null)).toBe("—");
    expect(formatMinuteValue(30)).toBe("30 min");
    expect(formatMinuteValue(12.5)).toBe("12.5 min");
  });

  it("derives personalised numbers from analysis fields", () => {
    expect(walkingRequirementOf(highRiskAnalysis)).toBe(10);
    expect(personalisedRequiredOf(highRiskAnalysis)).toBe(28);
    expect(extraDelayToleranceOf(highRiskAnalysis)).toBe(0);
    expect(personalisedRequiredOf(safeAnalysis)).toBe(28);
    expect(extraDelayToleranceOf(safeAnalysis)).toBe(62);
  });

  it("never reports extra delay tolerance for missed or unknown", () => {
    expect(
      extraDelayToleranceOf({
        ...safeAnalysis,
        risk_level: "missed",
        additional_delay_tolerance_minutes: 0,
      }),
    ).toBe(0);
    expect(
      extraDelayToleranceOf({
        ...safeAnalysis,
        risk_level: "unknown",
        additional_delay_tolerance_minutes: 0,
      }),
    ).toBe(0);
  });
});
