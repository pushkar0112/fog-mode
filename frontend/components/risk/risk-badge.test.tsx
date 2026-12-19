import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { RiskBadge } from "@/components/risk/risk-badge";

describe("RiskBadge", () => {
  it("renders the human label and score", () => {
    render(<RiskBadge level="high_risk" score={82} />);
    expect(screen.getByText("High risk")).toBeInTheDocument();
    expect(screen.getByText("82")).toBeInTheDocument();
  });

  it.each([
    ["safe", "Safe"],
    ["caution", "Caution"],
    ["missed", "Missed"],
    ["unknown", "Unverified"],
  ] as const)("renders %s as %s", (level, label) => {
    render(<RiskBadge level={level} />);
    expect(screen.getByText(label)).toBeInTheDocument();
  });

  it("falls back to Unverified for an unexpected backend value", () => {
    render(<RiskBadge level="something_new" />);
    expect(screen.getByText("Unverified")).toBeInTheDocument();
  });
});
