import path from "node:path";
import { defineConfig, devices } from "@playwright/test";

const apiPort = process.env.PLAYWRIGHT_API_PORT ?? "8000";
const webPort = process.env.PLAYWRIGHT_WEB_PORT ?? "3000";
const apiUrl = `http://127.0.0.1:${apiPort}`;
const webUrl = process.env.PLAYWRIGHT_BASE_URL ?? `http://localhost:${webPort}`;
const python =
  process.platform === "win32"
    ? path.resolve(__dirname, "../backend/.venv/Scripts/python.exe")
    : path.resolve(__dirname, "../backend/.venv/bin/python");

export default defineConfig({
  testDir: "./e2e",
  timeout: 60_000,
  expect: { timeout: 10_000 },
  fullyParallel: false,
  workers: 1,
  retries: process.env.CI ? 1 : 0,
  reporter: [["list"]],
  use: {
    baseURL: webUrl,
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
  },
  webServer: [
    {
      command: `npm run dev -- -p ${webPort}`,
      url: webUrl,
      env: { BACKEND_INTERNAL_URL: apiUrl },
      reuseExistingServer: true,
      timeout: 120_000,
    },
    {
      command: `"${python}" -m uvicorn app.main:app --port ${apiPort}`,
      cwd: path.resolve(__dirname, "../backend"),
      env: {
        TRAIN_DATA_PROVIDER: process.env.TRAIN_DATA_PROVIDER ?? "mock",
        RAILRADAR_API_KEY: process.env.RAILRADAR_API_KEY ?? "",
        MONITORING_SCHEDULER_ENABLED: process.env.MONITORING_SCHEDULER_ENABLED ?? "false",
        RATE_LIMIT_PER_MINUTE: process.env.RATE_LIMIT_PER_MINUTE ?? "100000",
        ...(process.env.DATABASE_URL ? { DATABASE_URL: process.env.DATABASE_URL } : {}),
      },
      url: `${apiUrl}/api/v1/health`,
      reuseExistingServer: true,
      timeout: 120_000,
    },
  ],
  projects: [
    {
      name: "chromium",
      use: { ...devices["Desktop Chrome"] },
      testIgnore: /.*\.mobile\.spec\.ts/,
    },
    {
      name: "mobile",
      use: { ...devices["iPhone 13"], browserName: "chromium" },
      testMatch: /.*\.mobile\.spec\.ts/,
    },
  ],
});
