import { test, expect, type Page } from "@playwright/test";
import { resolve } from "node:path";

async function signIn(page: Page, role: "operator" | "approver") {
  const key = "AXI_E2E_" + role.toUpperCase();
  await page.goto("/");
  await page.getByLabel("Login", { exact: true }).fill(process.env[key]!);
  await page
    .getByLabel("Password", { exact: true })
    .fill(process.env[key + "_PASSWORD"]!);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(
    page.getByRole("heading", { name: "Investigation overview" }),
  ).toBeVisible();
}
test("operator follows a real investigation to its evidence", async ({
  page,
}) => {
  await signIn(page, "operator");
  await expect(
    page.getByText("Compare callback and API observations for DEMO-42").first(),
  ).toBeVisible();
  if (process.env.AXI_CAPTURE === "1")
    await page.screenshot({ path: resolve("../../docs/images/overview.png") });
  await page.getByRole("button", { name: "New workflow" }).click();
  await page
    .getByLabel("Investigation objective")
    .fill("Investigate the status discrepancy for synthetic payment DEMO-42.");
  await page.getByRole("button", { name: "Start workflow" }).click();
  await expect(
    page.getByRole("heading", { name: "Evidence report" }),
  ).toBeVisible({ timeout: 45000 });
  await expect(
    page.getByText("10:02 UTC · DEMO-42 · snapshot status settled."),
  ).toBeVisible();
  await expect(page.getByText("demo-v1", { exact: true })).toBeVisible();
  if (process.env.AXI_CAPTURE === "1")
    await page.screenshot({
      path: resolve("../../docs/images/execution.png"),
      fullPage: true,
    });
  await page
    .getByRole("button", { name: "Knowledge", exact: false })
    .first()
    .click();
  await page
    .getByLabel("Question", { exact: true })
    .fill("How many callback retries?");
  await page.getByRole("button", { name: "Retrieve sources" }).click();
  await expect(
    page.getByText(/Version two permits three retries/).first(),
  ).toBeVisible();
});
test("independent reviewer approves a pending report", async ({ page }) => {
  await signIn(page, "approver");
  await page
    .getByRole("button", { name: "Audit", exact: false })
    .first()
    .click();
  await page.getByText("Inspect pending report").first().click();
  await expect(
    page.getByText(/independent trace before remediation/).first(),
  ).toBeVisible();
  await page.getByRole("button", { name: "Approve delivery" }).first().click();
  await expect(page.getByText("No reports awaiting review.")).toBeVisible();
});

test("an authenticated event stream resumes after its last event", async ({ page }) => {
  await signIn(page, "operator");
  const result = await page.evaluate(async () => {
    const read = async (route: string) => (await fetch("/bridge/v1/" + route)).json();
    const self = await read("me");
    const root = "tenants/" + self.tenants[0].id + "/runs";
    const runs = await read(root);
    const run = runs.find((r: { status: string }) => r.status === "COMPLETED");
    const history = await read(root + "/" + run.id + "/events");
    const cursor = history[history.length - 2].seq;
    const response = await fetch("/bridge/v1/" + root + "/" + run.id + "/stream", {
      headers: { "Last-Event-ID": String(cursor) },
    });
    return { text: await response.text(), cursor, last: history[history.length - 1].seq };
  });
  expect(result.text).toContain("id: " + result.last + "\n");
  expect(result.text).not.toContain("id: " + result.cursor + "\n");
  expect(result.text).toContain("event: end");
});
