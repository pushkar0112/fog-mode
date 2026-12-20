const { chromium } = require("../frontend/node_modules/playwright");
const fs = require("node:fs");
const path = require("node:path");
(async () => {
  const browser = await chromium.launch({
    ...(process.env.CHROME_PATH ? { executablePath: process.env.CHROME_PATH } : {})
  });
  const output = path.resolve("docs/m9-screens");
  fs.mkdirSync(output, { recursive: true });
  const results = [];
  for (const [width, height] of [[1920,1080],[1366,768],[768,1024],[390,844],[360,800]]) {
    for (const theme of ["dark","light"]) {
      const page = await browser.newPage({ viewport: { width, height } });
      await page.addInitScript((theme) => localStorage.setItem("fog-theme", theme), theme);
      const routes = width === 1366 ? ["/","/dashboard","/planner","/journeys","/risk","/alternatives","/notifications","/profiles","/flights","/demo","/settings","/login","/register"] : ["/dashboard"];
      for (const route of routes) {
        const started = Date.now();
        try {
          const response = await page.goto("http://localhost:3100" + route, { waitUntil: "networkidle", timeout: 120000 });
          await page.getByRole("heading", { level: 1 }).waitFor({ timeout: 30000 });
          await page.screenshot({ path: path.join(output, (route.replaceAll("/","-") || "-home") + "-" + width + "-" + theme + ".png") });
          results.push({ route, width, theme, status: response?.status(), elapsedMs: Date.now()-started, url: page.url(), overflow: await page.evaluate(() => document.documentElement.scrollWidth > innerWidth) });
        } catch (error) { results.push({ route, width, theme, error: String(error) }); }
      }
      await page.close();
    }
  }
  fs.writeFileSync(path.join(output, "measurements.json"), JSON.stringify(results,null,2));
  await browser.close();
})();
