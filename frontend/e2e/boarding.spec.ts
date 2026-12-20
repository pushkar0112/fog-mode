import path from "node:path";
import { expect, test } from "@playwright/test";

const EVIDENCE_DIR = path.resolve(__dirname, "../test-results/boarding-evidence");

async function createDemoJourney(page: import("@playwright/test").Page): Promise<string> {
  await page.goto("/planner");
  await page.getByRole("button", { name: /Load demo route/i }).click();
  const submit = page.getByRole("button", { name: /Create journey & analyze/i });
  await expect(submit).toBeEnabled();
  await submit.click();
  await expect(page).toHaveURL(/\/journeys\/[0-9a-f-]+$/);
  return page.url().split("/").pop() as string;
}

test("Smart Boarding Navigator books a berth, renders the 3D view and confirms boarding", async ({
  page,
  request,
}, testInfo) => {
  const journeyId = await createDemoJourney(page);
  try {
    await expect(page.getByRole("link", { name: /Smart boarding/i })).toBeVisible();
    await page.getByRole("link", { name: /Smart boarding/i }).click();
    await expect(page).toHaveURL(new RegExp(`/journeys/${journeyId}/boarding$`));
    await expect(page.getByRole("heading", { name: "Smart Boarding Navigator" })).toBeVisible();
    await expect(page.getByText(/Simulated visuals:/i)).toBeVisible();
    await expect(page.getByText(/never a real platform stopping position/i).first()).toBeVisible();

    const webgl = await page.evaluate(() => {
      const canvas = document.createElement("canvas");
      return Boolean(
        window.WebGLRenderingContext &&
          (canvas.getContext("webgl2") || canvas.getContext("webgl")),
      );
    });
    testInfo.annotations.push({ type: "webgl", description: String(webgl) });

    // Leg tabs and booking form are present before a booking exists.
    await expect(page.getByRole("tab", { name: /Leg 1/ })).toBeVisible();
    await expect(page.getByRole("tab", { name: /Leg 2/ })).toBeVisible();
    await expect(page.locator("#boarding-coach")).toHaveValue("B1");
    await expect(page.getByRole("button", { name: "Interior cutaway" })).toBeDisabled();

    await page.evaluate(() => {
      document
        .querySelectorAll<HTMLButtonElement>('button[aria-label="Dismiss notification"]')
        .forEach((button) => button.click());
    });

    if (webgl) {
      await expect(page.getByTestId("boarding-canvas")).toBeVisible();
      await page.waitForTimeout(1400);
      await page.screenshot({ path: path.join(EVIDENCE_DIR, "m5-boarding-exterior.png") });
    } else {
      await expect(page.getByText(/3D view is unavailable on this device/i)).toBeVisible();
    }

    // Select coach B2 and berth 20, then save the booking.
    await page.locator("#boarding-coach").selectOption("B2");
    await page.getByRole("button", { name: /^Berth 20, / }).click();
    await expect(page.getByRole("button", { name: "Save booking" })).toBeEnabled();
    await page.getByRole("button", { name: "Save booking" }).click();
    await expect(page.getByText("Booking saved", { exact: true }).first()).toBeVisible({
      timeout: 15_000,
    });
    await page.evaluate(() => {
      document
        .querySelectorAll<HTMLButtonElement>('button[aria-label="Dismiss notification"]')
        .forEach((button) => button.click());
    });
    await expect(page.getByRole("button", { name: "Booking saved" })).toBeDisabled();
    await expect(page.getByRole("button", { name: "Interior cutaway" })).toBeEnabled();
    await expect(page.getByText("Booking saved", { exact: true }).first()).toBeVisible();

    if (webgl) {
      // Focus animation on the booked coach, then inspect the cutaway.
      await page.getByRole("button", { name: "Focus booked coach" }).click();
      await page.waitForTimeout(1500);
      await page.screenshot({ path: path.join(EVIDENCE_DIR, "m5-boarding-focus.png") });
      await page.getByRole("button", { name: "Interior cutaway" }).click();
      await page.waitForTimeout(1500);
      await expect(page.getByTestId("boarding-canvas")).toBeVisible();
      await page.screenshot({ path: path.join(EVIDENCE_DIR, "m5-boarding-interior.png") });
    }

    // Accessible 2D plan renders the same illustrative layout.
    await page.evaluate(() => {
      document
        .querySelectorAll<HTMLButtonElement>('button[aria-label="Dismiss notification"]')
        .forEach((button) => button.click());
    });
    await page.getByRole("button", { name: "2D plan" }).click();
    await expect(page.getByTestId("coach-plan-2d").first()).toBeVisible();
    await expect(
      page.getByTestId("coach-plan-2d").first().getByText("Bay 3", { exact: true }).first(),
    ).toBeVisible();
    await expect(
      page.getByTestId("coach-plan-2d").first().getByText(/entrance-to-berth path/i),
    ).toBeVisible();
    await page.screenshot({ path: path.join(EVIDENCE_DIR, "m5-boarding-plan2d.png") });

    // Confirmation requires the explicit confirm step.
    await page.getByRole("button", { name: "Confirm boarding" }).click();
    await expect(page.getByText(/Confirm boarding FM1001/i).first()).toBeVisible();
    await page.screenshot({ path: path.join(EVIDENCE_DIR, "m5-boarding-confirm.png") });
    await page.getByRole("button", { name: "Yes, confirm boarding" }).click();
    await expect(page.getByText(/Boarded B2 · berth 20/i)).toBeVisible({ timeout: 15_000 });
    await expect(page.getByText("Boarding confirmed", { exact: true }).first()).toBeVisible();
    await page.screenshot({ path: path.join(EVIDENCE_DIR, "m5-boarding-confirmed.png") });

    // State persisted through the API.
    const boardingResp = await request.get(`/api/v1/journeys/${journeyId}/boarding`);
    expect(boardingResp.status()).toBe(200);
    const boarding = await boardingResp.json();
    expect(boarding.legs[0].booking.status).toBe("confirmed");
    expect(boarding.legs[0].booking.coach).toBe("B2");
    expect(boarding.legs[0].booking.berth_number).toBe(20);
    expect(boarding.legs[1].booking).toBeNull();

    const journeyResp = await request.get(`/api/v1/journeys/${journeyId}`);
    const journey = await journeyResp.json();
    expect(journey.legs[0].booking_class).toBe("3A");
    expect(journey.legs[0].booking_coach).toBe("B2");
    expect(journey.legs[0].booking_seat).toBe(20);
    expect(journey.legs[0].boarding_confirmed_at).toBeTruthy();

    // Switching legs resets the form for the other leg.
    await page.getByRole("tab", { name: /Leg 2/ }).click();
    await expect(page.getByRole("button", { name: "Save booking" })).toBeDisabled();
    await expect(page.getByText("Not booked", { exact: true }).first()).toBeVisible();
  } finally {
    await request.delete(`/api/v1/journeys/${journeyId}`);
  }
});
