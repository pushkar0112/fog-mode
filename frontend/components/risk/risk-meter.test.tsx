import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { BufferBar, RiskMeter } from "@/components/risk/risk-meter";

describe("RiskMeter", () => {
  it("exposes the score through an accessible meter", () => {
    render(<RiskMeter level="high_risk" score={82} />);
    const meter = screen.getByRole("meter");
    expect(meter).toHaveAttribute("aria-valuenow", "82");
    expect(meter).toHaveAttribute("aria-valuemin", "0");
    expect(meter).toHaveAttribute("aria-valuemax", "100");
    expect(screen.getByText("82")).toBeInTheDocument();
  });

  it("clamps the visual width without hiding a valid score", () => {
    render(<RiskMeter level="missed" score={100} label="Connection risk" />);
    expect(screen.getByRole("meter")).toHaveAttribute("aria-valuenow", "100");
  });
});

describe("BufferBar", () => {
  it("shows usable, required and remaining minutes", () => {
    render(<BufferBar available={40} required={18} buffer={-15} />);
    expect(screen.getByText(/40 min usable/)).toBeInTheDocument();
    expect(screen.getByText(/18 min required/)).toBeInTheDocument();
    expect(screen.getByText(/-15 min remaining/)).toBeInTheDocument();
  });

  it("handles unknown data without assuming zero", () => {
    render(<BufferBar available={null} required={null} buffer={null} />);
    expect(screen.getByText(/min usable/)).toBeInTheDocument();
    expect(screen.queryByText(/remaining/)).not.toBeInTheDocument();
  });
});
