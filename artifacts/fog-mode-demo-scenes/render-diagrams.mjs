const pw = await import("file:///Users/pushkarbhuyar/Documents/fogmode/frontend/node_modules/@playwright/test/index.js");
const { chromium } = pw.default;
import fs from "node:fs";
import path from "node:path";

const outDir = path.resolve("artifacts/fog-mode-demo-scenes");
const browser = await chromium.launch({ headless: true });
const page = await browser.newPage({ viewport: { width: 1920, height: 1080 } });

const files = [
  { html: "architecture-diagram.html", png: "architecture-diagram.png" },
  { html: "aws-diagram.html", png: "aws-diagram.png" },
  { html: "closing-screen.html", png: "closing-screen.png" },
];

for (const f of files) {
  const url = "file://" + path.resolve(outDir, f.html);
  await page.goto(url, { waitUntil: "load" });
  await page.waitForTimeout(500);
  await page.screenshot({ path: path.join(outDir, f.png), fullPage: false });
  console.log("rendered", f.png);
}

await browser.close();
console.log("done");
