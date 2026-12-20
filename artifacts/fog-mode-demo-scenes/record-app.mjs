const pw = await import("file:///Users/pushkarbhuyar/Documents/fogmode/frontend/node_modules/@playwright/test/index.js");
const { chromium, expect } = pw.default;
import fs from "node:fs";
import path from "node:path";

const outDir = path.resolve("artifacts/fog-mode-demo-scenes");
fs.mkdirSync(outDir, { recursive: true });

const browser = await chromium.launch({ headless: true });
const context = await browser.newContext({
  viewport: { width: 1920, height: 1080 },
  recordVideo: { dir: outDir, size: { width: 1920, height: 1080 } },
});
const page = await context.newPage();
page.setDefaultTimeout(30000);

const consoleErrors = [];
page.on("console", (msg) => {
  if (msg.type() === "error") consoleErrors.push(msg.text());
});
page.on("pageerror", (err) => consoleErrors.push(String(err)));

async function safe(label, fn) {
  try {
    await fn();
  } catch (error) {
    console.log(`[record] skipped/failed: ${label}: ${error?.message ?? error}`);
  }
}

async function wait(ms) {
  await page.waitForTimeout(ms);
}

// Scene 2: landing and dashboard.
await page.goto("http://127.0.0.1:3000/", { waitUntil: "networkidle" });
await wait(5000);
await page.goto("http://127.0.0.1:3000/dashboard", { waitUntil: "networkidle" });
await wait(6000);

// Scene 3: journey planning.
await page.goto("http://127.0.0.1:3000/planner", { waitUntil: "networkidle" });
await wait(2500);
await page.getByRole("button", { name: /Load demo route/i }).click();
await wait(2500);
const submit = page.getByRole("button", { name: /Create journey & analyze/i });
await expect(submit).toBeEnabled({ timeout: 15000 });
await submit.click();
await page.waitForURL(/\/journeys\/[0-9a-f-]+$/, { timeout: 30000 });
const journeyId = page.url().split("/").pop();
await wait(5000);

// Scene 4: delay and risk detection.
await safe("simulate delay", async () => {
  await page.getByRole("button", { name: /\+75 min/ }).click();
  await expect(page.getByText(/75 min delay simulated/i)).toBeVisible({ timeout: 25000 });
});
await wait(7000);

// Scene 5: Rescue Mode.
await safe("rescue mode", async () => {
  const rescue = page.getByTestId("rescue-mode");
  await expect(rescue).toBeVisible({ timeout: 20000 });
  await wait(4000);
  const firstAlternative = rescue.locator("li[data-testid^='rescue-alternative-']").first();
  await expect(firstAlternative).toBeVisible({ timeout: 15000 });
  const testId = await firstAlternative.getAttribute("data-testid");
  const trainNumber = (testId ?? "").replace("rescue-alternative-", "");
  await rescue.getByRole("button", { name: `Choose ${trainNumber}` }).click();
  const confirmGroup = rescue.getByRole("group", { name: `Confirm replan to ${trainNumber}` });
  await expect(confirmGroup).toBeVisible({ timeout: 15000 });
  await wait(3000);
  await confirmGroup.getByRole("button", { name: `Confirm replan to ${trainNumber}` }).click();
  await expect(page.getByText(`Replanned to ${trainNumber}`)).toBeVisible({ timeout: 25000 });
  await wait(6000);
});

// Smart Boarding Navigator.
await safe("boarding", async () => {
  await page.getByRole("link", { name: /Smart boarding/i }).click();
  await page.waitForURL(new RegExp(`/journeys/${journeyId}/boarding$`), { timeout: 20000 });
  await wait(4000);
  await page.locator("#boarding-coach").selectOption("B2");
  await page.getByRole("button", { name: /^Berth 20, / }).click();
  await page.getByRole("button", { name: "Save booking" }).click();
  await expect(page.getByText("Booking saved", { exact: true }).first()).toBeVisible({ timeout: 20000 });
  await wait(3000);
  await page.getByRole("button", { name: "Interior cutaway" }).click();
  await wait(4000);
  await page.getByRole("button", { name: "2D plan" }).click();
  await wait(3000);
  await page.getByRole("button", { name: "Confirm boarding" }).click();
  await wait(2000);
  await page.getByRole("button", { name: "Yes, confirm boarding" }).click();
  await expect(page.getByText(/Boarded B2 · berth 20/i)).toBeVisible({ timeout: 20000 });
  await wait(5000);
});

// Fog Companion.
await safe("companion", async () => {
  await page.goto(`http://127.0.0.1:3000/journeys/${journeyId}`, { waitUntil: "networkidle" });
  await page.getByRole("button", { name: /Ask Fog Companion/i }).click();
  const panel = page.getByTestId("companion-panel");
  await expect(panel).toBeVisible({ timeout: 15000 });
  await wait(2500);
  await page.getByTestId("companion-input").fill("What is my connection risk?");
  await page.getByTestId("companion-send").click();
  await wait(4000);
  await page.getByTestId("companion-input").fill("When is my train and platform?");
  await page.getByTestId("companion-send").click();
  await wait(4000);
  await page.getByTestId("companion-input").fill("Show my coach and berth in 3D");
  await page.getByTestId("companion-send").click();
  await wait(4000);
});

// Additional feature views.
await safe("risk board", async () => {
  await page.goto("http://127.0.0.1:3000/risk", { waitUntil: "networkidle" });
  await wait(5000);
});
await safe("alternatives", async () => {
  await page.goto("http://127.0.0.1:3000/alternatives", { waitUntil: "networkidle" });
  await wait(5000);
});
await safe("notifications", async () => {
  await page.goto("http://127.0.0.1:3000/notifications", { waitUntil: "networkidle" });
  await wait(5000);
});
await safe("demo", async () => {
  await page.goto("http://127.0.0.1:3000/demo", { waitUntil: "networkidle" });
  await wait(5000);
});
await safe("settings", async () => {
  await page.goto("http://127.0.0.1:3000/settings", { waitUntil: "networkidle" });
  await wait(5000);
});

// Cleanup demo journey.
await safe("cleanup", async () => {
  await page.evaluate(async (id) => {
    await fetch(`/api/v1/journeys/${id}`, { method: "DELETE" });
  }, journeyId);
});

await wait(3000);
await context.close();
await browser.close();

fs.writeFileSync(
  path.join(outDir, "console-errors.json"),
  JSON.stringify(consoleErrors, null, 2),
);
console.log("Recording complete. Console errors:", consoleErrors.length);
