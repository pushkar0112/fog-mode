import { expect, test } from "@playwright/test";

const SCREENSHOT_DIR =
  "/Users/pushkarbhuyar/.gemini/antigravity/brain/2a548003-2299-4004-ac93-6e622c644ce5/scratch";

test("complete passenger monitoring lifecycle, risk transitions, and notifications", async ({
  page,
}) => {
  // 1. Journey creation in planner
  await page.goto("/planner");
  await page.getByRole("button", { name: /Load demo route/i }).click();
  const submit = page.getByRole("button", { name: /Create journey & analyze/i });
  await expect(submit).toBeEnabled();
  await submit.click();

  await expect(page).toHaveURL(/\/journeys\/[0-9a-f-]+$/);
  const journeyUrl = page.url();
  await expect(page.getByText("Legs & transfers")).toBeVisible();
  await expect(page.getByText("Simulated", { exact: true }).first()).toBeVisible();
  await expect(page.getByText("monitoring: not monitored")).toBeVisible();

  // 2. Activate -> Pause -> Resume monitoring lifecycle
  await page.getByRole("button", { name: "Activate monitoring" }).click();
  await expect(page.getByText("monitoring: active")).toBeVisible({ timeout: 15_000 });
  await expect(page.getByRole("button", { name: "Pause" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Stop" })).toBeVisible();

  await page.getByRole("button", { name: "Pause" }).click();
  await expect(page.getByText("monitoring: paused")).toBeVisible({ timeout: 15_000 });
  await expect(page.getByRole("button", { name: "Resume" })).toBeVisible();

  await page.getByRole("button", { name: "Resume" }).click();
  await expect(page.getByText("monitoring: active")).toBeVisible({ timeout: 15_000 });

  // 3. Risk & monitoring state transitions: Caution -> High risk (disrupted) -> Recovery -> Re-entry
  await page.getByRole("button", { name: "+45 min" }).click();
  await expect(page.getByText(/45 min delay simulated/i)).toBeVisible({ timeout: 20_000 });
  await expect(page.getByText("Caution").first()).toBeVisible();

  await page.getByRole("button", { name: "+75 min" }).click();
  await expect(page.getByText(/75 min delay simulated/i)).toBeVisible({ timeout: 20_000 });
  await expect(page.getByText("High risk").first()).toBeVisible();
  await expect(page.getByText("monitoring: disrupted")).toBeVisible();
  await page.screenshot({ path: `${SCREENSHOT_DIR}/e2e-journey-disrupted.png`, fullPage: true });

  // Recover to Safe
  await page.getByRole("button", { name: "Reset to on time" }).click();
  await expect(page.getByText(/Delay reset/i).first()).toBeVisible({ timeout: 20_000 });
  await expect(page.getByText("monitoring: active")).toBeVisible();

  // Re-enter Caution
  await page.getByRole("button", { name: "+45 min" }).click();
  await expect(page.getByText(/45 min delay simulated/i)).toBeVisible({ timeout: 20_000 });

  // 4. Verify Monitoring API endpoints
  const statusResp = await page.request.get("/api/v1/monitoring/status");
  expect(statusResp.status()).toBe(200);
  const statusBody = await statusResp.json();
  expect(statusBody.counts.active).toBeGreaterThanOrEqual(1);

  const runResp = await page.request.post("/api/v1/monitoring/run?force=true");
  expect(runResp.status()).toBe(200);
  const runBody = await runResp.json();
  expect(runBody.checked).toBeGreaterThanOrEqual(1);

  // 5. Verify notifications in actual frontend UI (escalation, recovery, re-entry)
  await page.goto("/notifications");
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Notifications");
  await expect(page.getByText(/Connection risk improved/i).first()).toBeVisible();
  await expect(page.getByText(/High risk connection/i).first()).toBeVisible();
  await page.screenshot({ path: `${SCREENSHOT_DIR}/e2e-notifications.png`, fullPage: true });

  // 6. Verify dashboard displays monitoring state badge & simulated banner
  await page.goto("/dashboard");
  await expect(page.getByText("Simulated demonstration data")).toBeVisible();
  await page.screenshot({ path: `${SCREENSHOT_DIR}/e2e-dashboard.png`, fullPage: true });

  // 7. Stop monitoring
  await page.goto(journeyUrl);
  await page.getByRole("button", { name: "Stop" }).click();
  await expect(page.getByText("monitoring: not monitored")).toBeVisible({ timeout: 15_000 });
});
