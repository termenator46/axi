// Capture the provisioned dashboard while the acceptance stack is still running.
import { chromium } from "@playwright/test";

const browser = await chromium.launch({
  executablePath: process.env.AXI_CHROMIUM,
  args: ["--disable-gpu"],
});
try {
  const page = await browser.newPage({
    viewport: { width: 1520, height: 1290 },
  });
  await page.goto(
    "http://127.0.0.1:13001/d/axi-runtime/axi-runtime?orgId=1&from=now-3m&to=now&kiosk",
  );
  await page.getByText("Provider tokens", { exact: true }).first().waitFor();
  await page.waitForFunction(
    () => document.querySelectorAll("canvas").length >= 4,
  );
  await page.evaluate(() => document.fonts.ready);
  await page
    .waitForLoadState("networkidle", { timeout: 10000 })
    .catch(() => {});
  await page.screenshot({ path: process.env.AXI_GRAFANA_CAPTURE });
} finally {
  await browser.close();
}
