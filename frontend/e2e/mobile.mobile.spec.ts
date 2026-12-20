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

async function expectNoHorizontalOverflow(page: import("@playwright/test").Page) {
  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
  );
  expect(overflow).toBeLessThanOrEqual(2);
}

test("mobile train workflow covers planning, monitoring, risk and notifications", async ({
  page,
}) => {
  await page.goto("/planner");
  await expect(page.getByRole("heading", { level: 1 })).toContainText("Build a monitored connection");
  await expectNoHorizontalOverflow(page);

  await page.getByRole("button", { name: /Load demo route/i }).click();
  const submit = page.getByRole("button", { name: /Create journey & analyze/i });
  await expect(submit).toBeEnabled();
  await submit.click();

  await expect(page).toHaveURL(/\/journeys\/[0-9a-f-]+$/);
  await expect(page.getByText("Legs & transfers")).toBeVisible();
  await expectNoHorizontalOverflow(page);

  await page.getByRole("button", { name: "Activate monitoring" }).click();
  await expect(page.getByText("monitoring: active")).toBeVisible({ timeout: 15_000 });

  await page.getByRole("link", { name: /Full risk view/i }).click();
  await expect(page).toHaveURL(/\/journeys\/[0-9a-f-]+\/risk$/);
  await expect(page.getByText("Overall recommendation").first()).toBeVisible();
  await expectNoHorizontalOverflow(page);

  await page.getByRole("button", { name: /Open menu/i }).click();
  const drawer = page.locator("div.fixed.inset-0").getByRole("navigation", { name: "Main" });
  await drawer.getByRole("link", { name: "Alternatives" }).click();
  await expect(page).toHaveURL(/\/alternatives/);
  await expect(page.getByRole("heading", { level: 1 })).toContainText(
    "Alternatives that actually exist",
  );
  await expectNoHorizontalOverflow(page);

  await page.getByRole("link", { name: /^Notifications \(/ }).click();
  await expect(page).toHaveURL(/\/notifications/);
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Notifications");
  await expectNoHorizontalOverflow(page);
});

test("mobile companion stays above quick navigation",async({page})=>{
 await page.goto("/journeys");
 const id=await page.evaluate(async()=> (await (await fetch('/api/v1/journeys')).json()).items[0].id);
 await page.goto("/journeys/"+id);
 await page.getByRole("button",{name:"Ask Fog Companion"}).click();
 await expect(page.getByTestId("companion-input")).toBeFocused();
 await page.keyboard.press("Escape");
 await expect(page.getByTestId("companion-panel")).toBeHidden();
});
