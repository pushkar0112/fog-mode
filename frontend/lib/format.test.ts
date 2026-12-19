import { describe, expect, it } from "vitest";
import {
  formatDuration,
  formatFreshness,
  formatSignedMinutes,
  addDaysISO,
  formatTime,
  initials,
  localISODate,
  pluralize,
} from "@/lib/format";

describe("format helpers", () => {
  it("renders times in IST regardless of the host timezone", () => {
    expect(formatTime("2026-12-16T14:15:00+05:30")).toBe("14:15");
    expect(formatTime("2026-12-16T08:45:00Z")).toBe("14:15");
  });

  it("formats durations with hours and minutes", () => {
    expect(formatDuration(0)).toBe("0 min");
    expect(formatDuration(45)).toBe("45 min");
    expect(formatDuration(120)).toBe("2 hr");
    expect(formatDuration(135)).toBe("2 hr 15 min");
    expect(formatDuration(-20)).toBe("−20 min");
  });

  it("signs buffer minutes and keeps zero neutral", () => {
    expect(formatSignedMinutes(0)).toBe("0 min");
    expect(formatSignedMinutes(15)).toBe("+15 min");
    expect(formatSignedMinutes(-15)).toBe("−15 min");
  });

  it("describes freshness bands", () => {
    expect(formatFreshness(null)).toBe("No timestamp");
    expect(formatFreshness(10)).toBe("Just now");
    expect(formatFreshness(120)).toBe("2 min ago");
    expect(formatFreshness(7200)).toBe("2 hr ago");
  });

  it("computes calendar dates in IST rather than host local time", () => {
    // 18:31 UTC is 00:01 IST on the next day.
    expect(localISODate(new Date("2026-12-16T18:31:00Z"))).toBe("2026-12-17");
    expect(localISODate(new Date("2026-12-16T18:29:00Z"))).toBe("2026-12-16");
    expect(addDaysISO(0, new Date("2026-12-16T20:00:00Z"))).toBe("2026-12-17");
    expect(addDaysISO(1, new Date("2026-12-16T20:00:00Z"))).toBe("2026-12-18");
  });

  it("formats initials and pluralization", () => {
    expect(initials("Demo Passenger")).toBe("DP");
    expect(pluralize(1, "journey")).toBe("1 journey");
    expect(pluralize(3, "journey")).toBe("3 journeys");
  });
});
