import { defineConfig } from "@playwright/test";
export default defineConfig({
  testDir: "./e2e",
  workers: 1,
  retries: 0,
  timeout: 60_000,
  reporter: "list",
  outputDir: process.env.VC_ARTIFACTS || "test-results",
  use: {
    baseURL: process.env.VC_TEST_URL || "http://127.0.0.1:18765",
    channel: process.env.VC_BROWSER || "chrome",
    screenshot: "only-on-failure",
    viewport: { width: 1420, height: 960 },
    acceptDownloads: true,
  },
});
