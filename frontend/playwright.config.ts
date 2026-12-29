import { defineConfig, devices } from "@playwright/test";

// The end-to-end tests run against the read-only replay API (ADR 0019): recorded
// investigations, no database, no model calls. Set SUBSTANTIATE_CHROME_PATH to use a local
// Chromium binary instead of Playwright's download.
const chromePath = process.env.SUBSTANTIATE_CHROME_PATH;

export default defineConfig({
  testDir: "./e2e",
  workers: 1,
  reporter: [["list"]],
  use: {
    baseURL: "http://127.0.0.1:8011",
    trace: "retain-on-failure",
    launchOptions: chromePath ? { executablePath: chromePath } : {},
  },
  projects: [
    { name: "chromium", use: { ...devices["Desktop Chrome"] } },
    { name: "firefox", use: { ...devices["Desktop Firefox"] } },
    // WebKit needs system libraries (`sudo npx playwright install-deps`). It runs when asked.
    ...(process.env.E2E_WEBKIT
      ? [{ name: "webkit", use: { ...devices["Desktop Safari"] } }]
      : []),
  ],
  webServer: {
    command:
      "uv run uvicorn substantiate.api.composition:replay_app --factory --host 127.0.0.1 --port 8011",
    cwd: "..",
    url: "http://127.0.0.1:8011/v1/health",
    reuseExistingServer: !process.env.CI,
    timeout: 120_000,
  },
});
