import { test, expect } from "@playwright/test";

test("desktop sidebar preference survives reload", async ({ page, isMobile }) => {
  test.skip(isMobile, "Desktop sidebar only");
  await page.goto("/dashboard");
  await page.getByRole("button", { name: "Collapse sidebar" }).click();
  await expect(page.getByRole("link", { name: "Risk board" })).toBeVisible();
  await page.reload();
  await expect(page.getByRole("button", { name: "Expand sidebar" })).toBeVisible();
  await page.getByRole("button", { name: "Expand sidebar" }).click();
});
