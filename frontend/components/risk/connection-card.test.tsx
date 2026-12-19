import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { ConnectionCard } from "@/components/risk/connection-card";
import { highRiskAnalysis, safeAnalysis } from "@/test/fixtures";

describe("ConnectionCard", () => {
  it("summarises the transfer and risk verdict", () => {
    render(<ConnectionCard analysis={highRiskAnalysis} />);
    expect(screen.getByText(/Transfer at Chennai Central/)).toBeInTheDocument();
    expect(screen.getAllByText("High risk").length).toBeGreaterThan(0);
    expect(screen.getByText("−15 min")).toBeInTheDocument();
    expect(screen.getByText("1 alternative")).toBeInTheDocument();
    expect(screen.getByText(/Consider an earlier onward service/)).toBeInTheDocument();
  });

  it("reveals evidence and the deterministic calculation on demand", async () => {
    const user = userEvent.setup();
    render(<ConnectionCard analysis={highRiskAnalysis} />);

    expect(screen.queryByText(/Deterministic calculation/)).not.toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /why this result/i }));

    expect(screen.getByText(/Deterministic calculation/)).toBeInTheDocument();
    expect(screen.getByText(/Evidence/)).toBeInTheDocument();
    expect(
      screen.getByText(/Estimated arrival 13:10 → FM2001 departs 14:00/),
    ).toBeInTheDocument();
    expect(screen.getByText(/Final connection buffer/)).toBeInTheDocument();
    expect(screen.getByText(/Unknown\s+inputs never default to zero/i)).toBeInTheDocument();
  });

  it("does not show an alternatives badge for a safe connection", () => {
    render(<ConnectionCard analysis={safeAnalysis} />);
    expect(screen.getByText("Safe")).toBeInTheDocument();
    expect(screen.queryByText(/alternative/)).not.toBeInTheDocument();
  });
});
