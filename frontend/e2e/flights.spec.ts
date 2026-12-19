import { expect, test } from "@playwright/test";

test("flight mode displays minimal 3D aircraft Coming Soon experience", async ({ page }) => {
  await page.goto("/dashboard");
  await page.getByRole("link", { name: "Flight mode" }).click();
  await expect(page).toHaveURL(/\/flights/);

  await expect(page.getByText("FLIGHT MODE", { exact: true })).toBeVisible();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(
    "Something new is taking off.",
  );
  await expect(
    page.getByText("An exciting new way to monitor your flight connections is coming to Fog Mode."),
  ).toBeVisible();
  await expect(page.getByText("WORK IN PROGRESS")).toBeVisible();
  await expect(page.getByText("COMING SOON")).toBeVisible();
});

test("flight mode respects reduced-motion preference", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.goto("/flights");
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(
    "Something new is taking off.",
  );
});
