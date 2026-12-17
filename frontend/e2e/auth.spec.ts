import { expect, test } from "@playwright/test";

test("passenger can register, access dashboard, sign out, and sign back in", async ({ page }) => {
  const email = `e2e.${Date.now()}@example.com`;
  await page.goto("/register");
  await page.getByLabel("Full name").fill("E2E Passenger");
  await page.getByLabel("Email address").fill(email);
  await page.getByLabel("Password (8+ characters)").fill("StrongPass123!");
  await page.getByRole("button", { name: "Create account" }).click();

  await expect(page).toHaveURL(/\/dashboard/);
  await expect(page.getByText("E2E Passenger")).toBeVisible();
  await expect(page.getByText("authenticated")).toBeVisible();

  await page.getByRole("button", { name: "Sign out" }).click();
  await expect(page).toHaveURL(/\/login/);

  await page.getByLabel("Email address").fill(email);
  await page.getByLabel("Password").fill("StrongPass123!");
  await page.getByRole("button", { name: "Sign in" }).click();

  await expect(page).toHaveURL(/\/dashboard/);
  await expect(page.getByText("E2E Passenger")).toBeVisible();
});
