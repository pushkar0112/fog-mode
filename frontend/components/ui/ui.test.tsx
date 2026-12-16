import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { Switch } from "@/components/ui/field";
import { ToastProvider, useToast } from "@/components/ui/toast";

function ToastHarness() {
  const { toast } = useToast();
  return (
    <button
      type="button"
      onClick={() => toast({ title: "Saved", message: "Preferences updated", tone: "success" })}
    >
      fire
    </button>
  );
}

describe("Switch", () => {
  it("exposes a switch role and reports changes", async () => {
    const user = userEvent.setup();
    let value = false;
    const { rerender } = render(
      <Switch
        id="email"
        checked={value}
        onChange={(next) => {
          value = next;
        }}
        label="Email alerts"
        description="Send summaries"
      />,
    );
    const control = screen.getByRole("switch", { name: "Email alerts" });
    expect(control).toHaveAttribute("aria-checked", "false");
    await user.click(control);
    expect(value).toBe(true);
    rerender(
      <Switch id="email" checked onChange={() => {}} label="Email alerts" description="Send summaries" />,
    );
    expect(screen.getByRole("switch")).toHaveAttribute("aria-checked", "true");
  });
});

describe("ToastProvider", () => {
  it("shows a toast raised by a child", async () => {
    const user = userEvent.setup();
    render(
      <ToastProvider>
        <ToastHarness />
      </ToastProvider>,
    );
    await user.click(screen.getByRole("button", { name: "fire" }));
    expect(screen.getByText("Saved")).toBeInTheDocument();
    expect(screen.getByText("Preferences updated")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Dismiss notification" }));
    expect(screen.queryByText("Saved")).not.toBeInTheDocument();
  });
});
