// Capture the actual standalone workspace populated by scripts.live_validation.
import { chromium, expect } from "@playwright/test";
import { join } from "node:path";

const out = process.env.AXI_CAPTURE_DIR;
const browser = await chromium.launch({
  executablePath: process.env.AXI_CHROMIUM,
  args: ["--disable-gpu"],
});
async function login(role) {
  const page = await browser.newPage({
    viewport: { width: 1440, height: 1080 },
  });
  await page.goto(process.env.AXI_WEB_ORIGIN);
  const key = "AXI_E2E_" + role;
  await page.getByLabel("Login", { exact: true }).fill(process.env[key]);
  await page
    .getByLabel("Password", { exact: true })
    .fill(process.env[key + "_PASSWORD"]);
  await page.getByRole("button", { name: "Sign in" }).click();
  await page.getByRole("heading", { name: "Investigation overview" }).waitFor();
  return page;
}
try {
  const review = await login("APPROVER");
  await review.getByRole("button", { name: /Audit/ }).first().click();
  await review.getByText("Inspect pending report").first().click();
  await review.getByRole("heading", { name: "Evidence report" }).waitFor();
  await review.screenshot({ path: join(out, "approval.png") });
  await review.getByRole("button", { name: "Approve delivery" }).click();
  await review.getByText("No reports awaiting review.").waitFor();
  const page = await login("OPERATOR");
  for (const [name, pattern] of [
    ["payment", /Reconcile DEMO/],
    ["infrastructure", /Investigate gateway/],
    ["release", /Assess release RC/],
  ]) {
    await page.getByRole("button", { name: pattern }).first().click();
    await page.getByText("Evidence report", { exact: true }).waitFor();
    await expect(page.locator("code").first()).toHaveText(/^qwen2.5:/);
    await page.getByText(/MCP · generate_report · stage.completed/).waitFor();
    await page.screenshot({ path: join(out, name + ".png"), fullPage: true });
    if (name === "payment") {
      await page
        .locator(".execution-grid")
        .screenshot({ path: join(out, "timeline.png") });
      await page
        .locator(".report")
        .screenshot({ path: join(out, "citations.png") });
    }
    await page
      .getByRole("button", { name: /Overview/ })
      .first()
      .click();
  }
} finally {
  await browser.close();
}
