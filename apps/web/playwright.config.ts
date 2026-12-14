import { defineConfig, devices } from "@playwright/test";

// Runs against the local dev servers (scripts/dev.sh) with the installed Chrome: no browser download.
// Demo credentials are read from apps/api/var/dev-credentials.json at run time and never printed.
export default defineConfig({
  testDir: "e2e",
  timeout: 60_000,
  retries: 0,
  workers: 1,
  reporter: [["list"]],
  use: { baseURL: process.env.E2E_BASE_URL ?? "http://localhost:3000", channel: "chrome", trace: "off" },
  projects: [
    { name: "desktop", use: { ...devices["Desktop Chrome"], channel: "chrome" } },
    { name: "mobile", use: { ...devices["Pixel 7"], channel: "chrome" } },
  ],
});
