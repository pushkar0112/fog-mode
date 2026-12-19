import { expect, test } from "@playwright/test";

test("mobile navigation opens Flight Mode cleanly", async ({ page }) => {
  await page.goto("/dashboard");
  await page.getByRole("button", { name: /Open menu/i }).click();
  const drawer = page.locator("div.fixed.inset-0").getByRole("navigation", { name: "Main" });
  await drawer.getByRole("link", { name: "Flight mode" }).click();
  await expect(page).toHaveURL(/\/flights/);
  await expect(page.getByText("WORK IN PROGRESS")).toBeVisible();
  await expect(page.getByText("COMING SOON")).toBeVisible();
});
