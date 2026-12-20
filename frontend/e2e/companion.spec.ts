import { expect, test } from "@playwright/test";

async function createDemoJourney(page: import("@playwright/test").Page): Promise<string> {
  await page.goto("/planner");
  await page.getByRole("button", { name: /Load demo route/i }).click();
  const submit = page.getByRole("button", { name: /Create journey & analyze/i });
  await expect(submit).toBeEnabled();
  await submit.click();
  await expect(page).toHaveURL(/\/journeys\/[0-9a-f-]+$/);
  return page.url().split("/").pop() as string;
}

test("Fog Companion answers from real journey data and navigates to the boarding navigator", async ({
  page,
  request,
}) => {
  const journeyId = await createDemoJourney(page);
  try {
    // Deterministic provider is reported honestly before any question.
    await page.getByRole("button", { name: /Ask Fog Companion/i }).click();
    const panel = page.getByTestId("companion-panel");
    await expect(panel).toBeVisible();
    await expect(page.getByTestId("companion-provider")).toContainText(
      "Deterministic assistant (no AI model connected)",
    );

    // Deterministic reply from real backend risk data.
    await page.getByTestId("companion-input").fill("What is my connection risk?");
    await page.getByTestId("companion-send").click();
    await expect(panel.getByText(/MAS/i).first()).toBeVisible({ timeout: 15_000 });
    await expect(
      page.getByText("Deterministic assistant (no AI model connected)").first(),
    ).toBeVisible();

    // Train status reply names the real train number.
    await page.getByTestId("companion-input").fill("When is my train and platform?");
    await page.getByTestId("companion-send").click();
    await expect(panel.getByText(/FM1001/).first()).toBeVisible({ timeout: 15_000 });

    // No booking yet: companion offers the honest open-boarding action.
    await page.getByTestId("companion-input").fill("Show my berth in 3D");
    await page.getByTestId("companion-send").click();
    const openButton = panel.getByRole("button", { name: /Open 3D boarding navigator/i });
    await expect(openButton).toBeVisible({ timeout: 15_000 });
    await openButton.click();
    await expect(page).toHaveURL(new RegExp(`/journeys/${journeyId}/boarding`));

    // Save a real booking, then highlight it through the companion action.
    await page.goto(`/journeys/${journeyId}/boarding`);
    await page.locator("#boarding-coach").selectOption("B2");
    await page.getByRole("button", { name: /^Berth 20, / }).click();
    await page.getByRole("button", { name: "Save booking" }).click();
    await expect(page.getByText("Booking saved", { exact: true }).first()).toBeVisible({
      timeout: 15_000,
    });

    await page.goto(`/journeys/${journeyId}`);
    await page.getByRole("button", { name: /Ask Fog Companion/i }).click();
    await page.getByTestId("companion-input").fill("Show my coach and berth in 3D");
    await page.getByTestId("companion-send").click();
    const highlightButton = panel.getByRole("button", {
      name: /Show berth 20 in 3D cutaway/i,
    });
    await expect(highlightButton).toBeVisible({ timeout: 15_000 });
    await highlightButton.click();
    await expect(page).toHaveURL(
      new RegExp(`/journeys/${journeyId}/boarding\\?.*coach=B2.*berth=20.*view=interior`),
    );
    await expect(page.getByText(/Berth 20/).first()).toBeVisible({ timeout: 15_000 });
  } finally {
    await request.delete(`/api/v1/journeys/${journeyId}`);
  }
});

test("Fog Companion proposes a replan but only applies it after confirmation on a delayed journey", async ({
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
    await page.getByRole("button", { name: "Activate monitoring" }).click();
    await expect(page.getByText("monitoring: active")).toBeVisible({ timeout: 15_000 });
    await page.getByRole("button", { name: "+75 min" }).click();
    await expect(page.getByText(/75 min delay simulated/i)).toBeVisible({
      timeout: 20_000,
    });
    await expect(page.getByTestId("rescue-mode")).toBeVisible({ timeout: 15_000 });

    const before = await page.evaluate(async (id) => {
      const res = await fetch(`/api/v1/journeys/${id}`);
      return res.json();
    }, journeyId);
    expect(before.legs[1].train.number).toBe("FM2001");

    await page.getByRole("button", { name: /Ask Fog Companion/i }).click();
    const panel2 = page.getByTestId("companion-panel");
    await page.getByTestId("companion-input").fill("What alternatives do I have?");
    await page.getByTestId("companion-send").click();
    await expect(panel2.getByText(/Rescue Mode is active/i)).toBeVisible({
      timeout: 15_000,
    });

    const confirmButton = panel2.getByRole("button", { name: /Confirm replan to /i });
    await expect(confirmButton).toBeVisible({ timeout: 15_000 });
    await confirmButton.click();
    await expect(panel2.getByText("Replan confirmed")).toBeVisible({ timeout: 20_000 });

    await expect(page.getByText("Plan updated", {exact:true})).toBeVisible();
    await expect(panel2.getByText("Replan confirmed")).toBeVisible();
    const after = await page.evaluate(async (id) => {
      const res = await fetch(`/api/v1/journeys/${id}`);
      return res.json();
    }, journeyId);
    expect(after.legs[1].train.number).not.toBe("FM2001");
  } finally {
    await request.delete(`/api/v1/journeys/${journeyId}`);
  }
});
