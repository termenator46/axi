import { defineConfig } from "@playwright/test";
export default defineConfig({
  testDir: "./e2e",
  workers: 1,
  timeout: 90000,
  retries: 0,
  use: {
    baseURL: process.env.AXI_WEB_ORIGIN,
    viewport: { width: 1440, height: 1000 },
    launchOptions: process.env.AXI_CHROMIUM
      ? {
          executablePath: process.env.AXI_CHROMIUM,
          args: ["--no-sandbox", "--disable-dev-shm-usage", "--disable-gpu"],
        }
      : {},
  },
});
