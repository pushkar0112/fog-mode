import { expect, test } from "@playwright/test";

test("mobile shell exposes navigation and key screens", async ({ page }) => {
  await page.goto("/dashboard");
  await expect(page.getByText("Simulated demonstration data")).toBeVisible();

  await page.getByRole("button", { name: /Open menu/i }).click();
  const drawer = page.locator("div.fixed.inset-0").getByRole("navigation", { name: "Main" });
  await expect(drawer).toBeVisible();
  await drawer.getByRole("link", { name: "Risk board" }).click();
  await expect(page).toHaveURL(/\/risk/);
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(/Every connection, one verdict/);

  await page.getByRole("link", { name: "Plan", exact: true }).click();
  await expect(page).toHaveURL(/\/planner/);
  await expect(page.getByRole("heading", { level: 1 })).toContainText("Build a monitored connection");
});
