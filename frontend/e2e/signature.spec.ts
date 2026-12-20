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

test("demo compares both passengers independently of scenario injection", async ({ page }) => {
  await page.goto("/demo");
  const a = page.getByTestId("margin-0");
  const b = page.getByTestId("margin-1");
  await expect(a).toContainText("+15 min");
  await expect(a).toContainText("Caution");
  await expect(b).toContainText("−3 min");
  await expect(b).toContainText("High risk");
  await page.getByRole("button", {name:"On time",exact:true}).click();
  await expect(a).toContainText("+60 min");
  await expect(b).toContainText("+42 min");
  await page.getByRole("button", {name:"+75 min",exact:true}).click();
  await expect(a).toContainText("−15 min");
  await expect(b).toContainText("−33 min");
  await page.getByRole("button", {name:"+95 min",exact:true}).click();
  await expect(page.getByText(/5 min after departure/)).toBeVisible();
  await expect(a).toContainText("Missed");
});

test("phone comparison fits and recovers when the calculation fails", async ({page}) => {
  await page.setViewportSize({width:360,height:800});
  const endpoint = "**/connections/compare";
  await page.route(endpoint, route => route.fulfill({status:503,body:"Unavailable"}));
  await page.goto("/demo");
  await expect(page.getByText(/Couldn’t compare/)).toBeVisible();
  await page.unroute(endpoint);
  await page.getByRole("button",{name:"Retry",exact:true}).click();
  await expect(page.getByTestId("margin-1")).toContainText("−3 min");
  await expect(page.getByRole("link",{name:/45 min breakdown/})).toBeInViewport({ratio:1});
  expect(await page.evaluate(()=> document.documentElement.scrollWidth)).toBeLessThanOrEqual(360);
});
