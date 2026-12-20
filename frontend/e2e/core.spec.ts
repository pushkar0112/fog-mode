import { expect, test } from "@playwright/test";

test("landing page explains the product and opens the dashboard", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("heading", { level: 1 })).toContainText("Know before");
  await expect(page.getByText("This demo is fully simulated")).toBeVisible();
  await expect(page.getByText("Five verdicts.", { exact: false })).toBeVisible();

  await page.getByRole("link", { name: /Open dashboard/i }).first().click();
  await expect(page).toHaveURL(/\/dashboard/);
  await expect(page.getByText("Simulated demonstration data")).toBeVisible();
});

test("dashboard, risk board and alternatives render live backend data", async ({ page }) => {
  await page.goto("/dashboard");
  await expect(page.getByRole("heading", { level: 1 })).toContainText(/Good (morning|afternoon|evening)/);
  await expect(page.getByText("Simulated demonstration data")).toBeVisible();
  await expect(page.getByRole("heading", { name: "Active journeys" })).toBeVisible();
  await expect(page.getByText(/Next departure/i)).toBeVisible();

  await page.goto("/risk");
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(/Every connection, one verdict/);
  await expect(page.getByText("Journeys by severity")).toBeVisible();
  await expect(page.getByText("Overall recommendation")).toBeVisible();
  await page.getByRole("button", { name: /Why this result\?/ }).first().click();
  await expect(page.getByText("Deterministic calculation")).toBeVisible();

  await page.goto("/alternatives");
  await expect(
    page.getByRole("heading", { level: 1 }),
  ).toHaveText(/Alternatives that actually exist/);
  await expect(page.getByText(/no seat availability/i).first()).toBeVisible();
});

test("planner creates a journey, simulates a delay and produces recovery data", async ({ page }) => {
  await page.goto("/planner");
  await page.getByRole("button", { name: /Load demo route/i }).click();
  await expect(page.getByText(/Estimated margin/)).toBeVisible();
  const submit = page.getByRole("button", { name: /Create journey & analyze/i });
  await expect(submit).toBeEnabled();
  await submit.click();

  await expect(page).toHaveURL(/\/journeys\/[0-9a-f-]+$/);
  await expect(page.getByRole("heading", { level: 1 })).toContainText("Bengaluru");
  await expect(page.getByText("Legs & transfers")).toBeVisible();

  await page.getByRole("button", { name: "+75 min" }).click();
  await expect(page.getByText(/75 min delay simulated/i)).toBeVisible({ timeout: 20_000 });
  await expect(page.getByText("High risk").first()).toBeVisible();

  await page.getByRole("link", { name: /Find alternatives/i }).click();
  await expect(page).toHaveURL(/\/alternatives/);
  await expect(page.getByText(/FM2005/).first()).toBeVisible();

  await page.goto("/notifications");
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Notifications");
  await expect(page.getByText(/delay/i).first()).toBeVisible();
});

test("demo lab applies scenarios and settings persist", async ({ page }) => {
  await page.goto("/demo");
  await expect(page.getByRole("heading", { level: 1 })).toContainText("One delay.");
  await page.getByRole("button", { name: /Run all scenarios/i }).click();
  await expect(page.getByText("All scenarios applied")).toBeVisible({ timeout: 30_000 });

  // Every scenario should now match its expected verdict; assert the most
  // severe card explicitly so the test catches a partial re-injection.
  const missedCard = page.getByTestId("scenario-D");
  await expect(missedCard.getByText("matches")).toBeVisible();
  await expect(missedCard.getByText("Missed", { exact: true }).first()).toBeVisible();

  await page.goto("/settings");
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Settings");
  const delaySwitch = page.getByRole("switch", { name: "Delay increases" });
  const initially = await delaySwitch.getAttribute("aria-checked");
  await delaySwitch.click();
  await page.getByRole("button", { name: /Save changes/i }).first().click();
  await expect(page.getByText("Preferences saved")).toBeVisible({ timeout: 15_000 });
  await page.reload();
  await expect(delaySwitch).toHaveAttribute("aria-checked", initially === "true" ? "false" : "true");

  // Restore the preference so repeated runs remain idempotent.
  await delaySwitch.click();
  await page.getByRole("button", { name: /Save changes/i }).first().click();
  await expect(page.getByText("Preferences saved")).toBeVisible({ timeout: 15_000 });
  await page.reload();
  await expect(delaySwitch).toHaveAttribute("aria-checked", initially!);
});
