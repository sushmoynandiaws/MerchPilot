import { expect, test } from "@playwright/test";

test("PO impact stays read-only and priority filters agree across modules", async ({
  page,
}) => {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  const button = (name: string) =>
    page.getByRole("button", { name, exact: true });
  await page.setViewportSize({ width: 1440, height: 980 });
  await page.goto("/#Orders/2/0/Verification");
  await button("Review change impact").click();
  await expect(page.getByLabel("Scenario quantity")).toHaveValue("2000");
  await page.getByLabel("Compare revision").selectOption("2");
  await expect(page.getByText(/Initial terms verified/)).toBeVisible();
  await page.getByLabel("Compare revision").selectOption("current");
  await page.getByLabel("Scenario quantity").fill("2200");
  await button("Calculate impact").click();
  await expect(page.locator(".impact-grid")).toContainText("+200 pcs");
  await expect(page.locator(".impact-grid")).toContainText("USD +1130.00");
  await page.screenshot({
    path: "test-results/phase2-impact.png",
    fullPage: true,
  });
  await page.getByLabel("Scenario quantity").fill("2500");
  await button("Calculate impact").click();
  await expect(page.locator(".impact-grid")).toContainText("+500 pcs");
  await page.setViewportSize({ width: 390, height: 844 });
  await page.screenshot({
    path: "test-results/phase2-phone.png",
    fullPage: true,
  });
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(390);
  const comparison = page.locator(".comparison");
  expect(
    await comparison.evaluate((el) => el.scrollWidth <= el.clientWidth),
  ).toBe(true);
  await button("Reset").click();
  await expect(page.getByLabel("Scenario quantity")).toHaveValue("2000");
  await expect(page.locator(".impact-grid")).toContainText("USD 0.00");
  await page.setViewportSize({ width: 1440, height: 980 });
  await button("Open verification").click();
  await button("BI Dashboard").click();
  const escalated = page.getByRole("button", { name: /^Escalated ·/ });
  const count = Number((await escalated.innerText()).split("·")[1]);
  expect(count).toBeGreaterThan(0);
  await escalated.click();
  await expect(page.getByLabel("Overdue only")).toBeChecked();
  await expect(page.locator(".work tbody tr")).toHaveCount(count);
  await page.screenshot({ path: "test-results/phase2-escalations.png" });
  await button("Workload").click();
  await expect(
    page.getByRole("heading", { name: "Owner workload" }),
  ).toBeVisible();
  await button("Reply tracking").click();
  await expect(page.getByLabel("Reply status")).toBeVisible();
  await button("Reports").click();
  await page.getByLabel("Report type").selectOption("Follow-ups");
  await expect(page.getByText(/Open order actions/)).toBeVisible();
  expect(errors).toEqual([]);
});
