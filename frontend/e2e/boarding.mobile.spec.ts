import path from "node:path";
import { expect, test } from "@playwright/test";

const EVIDENCE_DIR = path.resolve(__dirname, "../test-results/boarding-evidence");

test("Smart Boarding Navigator fits a mobile viewport and offers the 2D plan", async ({
  page,
  request,
}) => {
  await page.goto("/planner");
  await page.getByRole("button", { name: /Load demo route/i }).click();
  const submit = page.getByRole("button", { name: /Create journey & analyze/i });
  await expect(submit).toBeEnabled();
  await submit.click();
  await expect(page).toHaveURL(/\/journeys\/[0-9a-f-]+$/);
  const journeyId = page.url().split("/").pop() as string;
  try {
    await page.getByRole("link", { name: /Smart boarding/i }).click();
    await expect(page).toHaveURL(new RegExp(`/journeys/${journeyId}/boarding$`));
    await expect(page.getByRole("heading", { name: "Smart Boarding Navigator" })).toBeVisible();

    await page.getByRole("button", { name: /^Berth 12, / }).click();
    await page.getByRole("button", { name: "Save booking" }).click();
    await expect(page.getByText("Booking saved", { exact: true }).first()).toBeVisible({
      timeout: 15_000,
    });
    await page.evaluate(() => {
      document
        .querySelectorAll<HTMLButtonElement>('button[aria-label="Dismiss notification"]')
        .forEach((button) => button.click());
    });

    await page.getByRole("button", { name: "2D plan" }).click();
    await expect(page.getByTestId("coach-plan-2d").first()).toBeVisible();
    await page.screenshot({
      path: path.join(EVIDENCE_DIR, "m5-boarding-mobile.png"),
      fullPage: true,
      scale: "css",
    });

    const overflow = await page.evaluate(() => ({
      scrollWidth: document.documentElement.scrollWidth,
      innerWidth: window.innerWidth,
    }));
    expect(overflow.scrollWidth).toBeLessThanOrEqual(overflow.innerWidth + 1);
  } finally {
    await request.delete(`/api/v1/journeys/${journeyId}`);
  }
});
