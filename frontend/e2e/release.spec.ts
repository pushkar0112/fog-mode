import { test, expect } from "@playwright/test";

test("personal display settings survive navigation and reload", async ({
  page,
}) => {
  await page.goto("/dashboard");
  await expect(page.getByLabel("Journey at a glance")).toBeVisible();
  const simple = page.getByRole("button", { name: "Simple mode" });
  await simple.click();
  await expect(page.getByText("Highest risk", { exact: true })).toBeHidden();
  await page.getByRole("button", { name: "Use light theme" }).click();
  await page.reload();
  await expect(simple).toHaveAttribute("aria-pressed", "true");
  await page.getByRole("button", { name: "Use midnight theme" }).click();
  await simple.click();
  await expect(page.getByText("Highest risk", { exact: true })).toBeVisible();
});

test("full journey from disruption through confirmed replan and onward boarding", async ({
  page,
  request,
}) => {
  test.setTimeout(100000);
  await page.goto("/planner");
  const button = (name: string | RegExp) =>
    page.getByRole("button", { name, exact: typeof name === "string" });
  await button(/Load demo route/i).click();
  await button(/Create journey & analyze/i).click();
  await page.waitForURL(/journeys\/[a-f0-9-]+$/);
  const id = page.url().split("/").pop();
  try {
    await button("Reset to on time").click();
    await expect(page.getByText("Delay reset", {exact:true}).first()).toBeVisible();
    await button("Activate monitoring").click();
    await expect(page.getByText("monitoring: active")).toBeVisible();
    await button("+75 min").click();
    await expect(page.getByText("75 min delay simulated", {exact:true}).first()).toBeVisible();
    const panel = page.getByTestId("rescue-mode");
    const first = panel
      .locator("li[data-testid^='rescue-alternative-']")
      .first();
    await first.getByRole("button", { name: /^Choose / }).click();
    await panel.getByRole("button", { name: /^Confirm replan to / }).click();
    await expect(panel.getByText(/Recovery applied/i).first()).toBeVisible();
    const trip = await (await request.get("/api/v1/journeys/" + id)).json();
    expect(trip.legs[1].train.number).not.toBe("FM2001");
    expect(trip.monitoring_state).toBe("active");
    await page.getByRole("link", { name: /Smart boarding/i }).click();
    await page.getByRole("tab", { name: /Leg 2/ }).click();
    await page.locator("#boarding-coach").selectOption("B2");
    await button(/^Berth 20, /).click();
    await button("Save booking").click();
    await expect(button("Booking saved")).toBeDisabled();
    await button("2D plan").click();
    await button("Confirm boarding").click();
    await button("Yes, confirm boarding").click();
    await expect(page.getByText(/Boarded B2 · berth 20/i)).toBeVisible();
  } finally {
    await request.delete("/api/v1/journeys/" + id);
  }
});
