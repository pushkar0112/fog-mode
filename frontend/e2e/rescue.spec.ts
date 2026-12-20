import { expect, test } from "@playwright/test";

test("Rescue Mode activates on disruption and confirmed replan updates journey and monitoring", async ({
  page,
  request,
}, testInfo) => {
  await page.goto("/planner");
  await page.getByRole("button", { name: /Load demo route/i }).click();
  const submit = page.getByRole("button", { name: /Create journey & analyze/i });
  await expect(submit).toBeEnabled();
  await submit.click();
  await expect(page).toHaveURL(/\/journeys\/[0-9a-f-]+$/);
  const journeyId = page.url().split("/").pop() as string;

  await page.getByRole("button", { name: "Activate monitoring" }).click();
  await expect(page.getByText("monitoring: active")).toBeVisible({ timeout: 15_000 });
  await page.getByRole("button", { name: "+75 min" }).click();
  await expect(page.getByText(/75 min delay simulated/i)).toBeVisible({ timeout: 20_000 });

  const rescue = page.getByTestId("rescue-mode");
  await expect(rescue).toBeVisible({ timeout: 15_000 });
  await expect(rescue.getByText("Intelligent Rescue Mode")).toBeVisible();
  await expect(rescue.getByText(/Ticket availability is not checked/i).first()).toBeVisible();

  const overnight = rescue.getByTestId("rescue-alternative-FM4001");
  await expect(overnight).toContainText("00:10");
  const trip = await (await request.get("/api/v1/journeys/" + journeyId)).json();
  const nextDay = new Date(trip.travel_date + "T00:00:00Z");
  nextDay.setUTCDate(nextDay.getUTCDate() + 1);
  const arrivalLabel = new Intl.DateTimeFormat("en-GB", {
    weekday: "short", day: "numeric", month: "short", timeZone: "Asia/Kolkata",
  }).format(nextDay);
  await expect(overnight).toContainText(arrivalLabel);

  const firstAlternative = rescue.locator("li[data-testid^='rescue-alternative-']").first();
  await expect(firstAlternative).toBeVisible();
  const trainNumber = (
    (await firstAlternative.getAttribute("data-testid")) ?? ""
  ).replace("rescue-alternative-", "");
  expect(trainNumber).not.toBe("");
  await expect(firstAlternative.getByText(/Needs \d+ min/)).toBeVisible();
  await expect(
    firstAlternative.getByText(/Current running status|Timetable only/).first(),
  ).toBeVisible();

  await rescue.getByRole("button", { name: `Choose ${trainNumber}` }).click();
  const confirmGroup = rescue.getByRole("group", {
    name: `Confirm replan to ${trainNumber}`,
  });
  await expect(confirmGroup).toBeVisible();
  await expect(confirmGroup.getByText(/Booking details for the replaced train/i)).toBeVisible();
  await expect(
    confirmGroup.getByText(/Ticket availability and fares are not checked/i),
  ).toBeVisible();

  const tripBefore = await page.evaluate(async (id) => {
    const res = await fetch(`/api/v1/journeys/${id}`);
    return res.json();
  }, journeyId);
  expect(tripBefore.legs[1].train.number).toBe("FM2001");

  await confirmGroup.getByRole("button", { name: `Confirm replan to ${trainNumber}` }).click();
  await expect(page.getByText(`Replanned to ${trainNumber}`)).toBeVisible({ timeout: 20_000 });

  await expect(rescue.getByText(/Recovery applied/i).first()).toBeVisible({ timeout: 15_000 });
  await expect(rescue.getByText("Replaced FM2001")).toBeVisible();
  await expect(rescue.getByText(/Old booking invalidated/i).first()).toBeVisible();
  await expect(page.getByText("monitoring: active")).toBeVisible();

  const tripAfter = await page.evaluate(async (id) => {
    const res = await fetch(`/api/v1/journeys/${id}`);
    return res.json();
  }, journeyId);
  expect(tripAfter.legs[1].train.number).toBe(trainNumber);
  expect(["high_risk", "missed"]).not.toContain(tripAfter.worst_risk);
  expect(tripAfter.monitoring_state).toBe("active");

  const rescueResp = await request.get(`/api/v1/journeys/${journeyId}/rescue`);
  expect(rescueResp.status()).toBe(200);
  const rescueBody = await rescueResp.json();
  expect(rescueBody.activated).toBe(false);
  expect(rescueBody.active_replan.previous_onward.train_number).toBe("FM2001");
  expect(rescueBody.active_replan.alternative_train.number).toBe(trainNumber);

  await page.screenshot({ path: testInfo.outputPath("e2e-rescue-recovery.png"), fullPage: true });

  const deleted = await request.delete(`/api/v1/journeys/${journeyId}`);
  expect(deleted.status()).toBe(204);
});

declare global {
  interface Window {
    __csrfHeader?: () => Record<string, string>;
  }
}

async function jsonFetch(
  page: import("@playwright/test").Page,
  method: string,
  url: string,
  body?: unknown,
): Promise<{ ok: boolean; status: number; data: Record<string, unknown> }> {
  return page.evaluate(
    async ({ method, url, body }) => {
      const csrfPart = document.cookie
        .split(";")
        .map((part) => part.trim())
        .find((part) => part.startsWith("fogmode_csrf_token="));
      const csrf = csrfPart
        ? decodeURIComponent(csrfPart.slice("fogmode_csrf_token=".length))
        : null;
      const res = await fetch(url, {
        method,
        headers: {
          "Content-Type": "application/json",
          ...(csrf ? { "X-CSRF-Token": csrf } : {}),
        },
        body: body === undefined ? undefined : JSON.stringify(body),
      });
      let data: Record<string, unknown> = {};
      try {
        data = await res.json();
      } catch {
        data = {};
      }
      return { ok: res.ok, status: res.status, data };
    },
    { method, url, body },
  );
}

test("Rescue Mode alternatives reflect the passenger profile in the journey UI", async ({
  page,
  request,
}) => {
  await page.goto("/dashboard");
  await expect(page.getByText("Simulated demonstration data")).toBeVisible();

  const created = await jsonFetch(page, "POST", "/api/v1/transfer-profiles", {
    name: `E2E slow walker ${Date.now()}`,
    profile_type: "heavy_luggage",
    walking_minutes: 45,
    boarding_allowance_minutes: 10,
    safety_buffer_minutes: 8,
    heavy_luggage: true,
  });
  expect(created.status).toBe(201);
  const profileId = created.data.id as string;
  expect(profileId).toBeTruthy();

  const today = new Date();
  const travelDate = new Date(today.getTime() + 40 * 86400000).toISOString().slice(0, 10);
  const trip = await jsonFetch(page, "POST", "/api/v1/journeys", {
    name: "E2E rescue profile journey",
    travel_date: travelDate,
    legs: [
      { train_number: "FM1001", from_station_code: "SBC", to_station_code: "MAS" },
      { train_number: "FM2001", from_station_code: "MAS", to_station_code: "BZA" },
    ],
  });
  expect(trip.status).toBe(201);
  const journeyId = (trip.data.journey as { id: string }).id;

  try {
    const assigned = await jsonFetch(
      page,
      "PUT",
      `/api/v1/journeys/${journeyId}/transfer-profile`,
      { profile_id: profileId },
    );
    expect(assigned.ok).toBe(true);

    await page.goto(`/journeys/${journeyId}`);
    await expect(page.getByText("Legs & transfers")).toBeVisible();
    await page.getByRole("button", { name: "+75 min" }).click();
    await expect(page.getByText(/75 min delay simulated/i)).toBeVisible({ timeout: 20_000 });

    const rescue = page.getByTestId("rescue-mode");
    await expect(rescue).toBeVisible({ timeout: 15_000 });
    await expect(rescue.getByText(/assigned to this journey/)).toBeVisible();

    const firstAlternative = rescue.locator("li[data-testid^='rescue-alternative-']").first();
    await expect(firstAlternative.getByText(/Needs 63 min/)).toBeVisible({ timeout: 15_000 });
    await expect(
      firstAlternative.getByText(/walk 45 \+ boarding 10 \+ safety 8/),
    ).toBeVisible();
  } finally {
    await request.delete(`/api/v1/journeys/${journeyId}`);
    await request.delete(`/api/v1/transfer-profiles/${profileId}`);
  }
});
