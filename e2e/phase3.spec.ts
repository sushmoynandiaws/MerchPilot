import { test, expect } from "@playwright/test";

test("briefing, scoped analytics and conversational Copilot work on desktop and phone", async ({
  page,
}) => {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  const button = (name: string) =>
    page.getByRole("button", { name, exact: true });
  await page.setViewportSize({ width: 1440, height: 960 });
  await page.goto("/#Daily%20Briefing");
  await expect(
    page.getByRole("heading", { name: "Priority actions" }),
  ).toBeVisible();
  await expect(
    page.getByRole("heading", { name: "Shipment watch" }),
  ).toBeVisible();
  await page.screenshot({ path: "test-results/phase3-briefing.png" });
  const dl = page.waitForEvent("download");
  await page.getByRole("link", { name: "Download briefing" }).click();
  expect((await dl).suggestedFilename()).toMatch(/briefing.*\.xlsx$/);
  await button("BI Dashboard").click();
  const trends = page
    .locator("section")
    .filter({ has: page.getByRole("heading", { name: "Advanced analytics" }) });
  await trends.getByLabel("Period").selectOption("7");
  await expect(trends.locator("table tbody tr").first()).toBeVisible();
  await expect(trends.locator("table tbody tr")).toHaveCount(7);
  await trends
    .getByRole("combobox", { name: "Factory", exact: true })
    .selectOption("Delta Knits");
  await expect(trends.locator("table tbody tr")).toHaveCount(7);
  await page.screenshot({ path: "test-results/phase3-analytics.png" });
  await button("AI Copilot").click();
  const q = page.getByRole("textbox", { name: "Question", exact: true });
  await q.fill("Increase PO-7802 by 200 pieces");
  await button("Ask Copilot").click();
  const answer = page.getByRole("region", { name: "Copilot answer" });
  await expect(answer).toContainText("2200");
  await q.fill("What about 2500 instead?");
  await button("Ask Copilot").click();
  await expect(answer).toContainText("2500");
  await expect(answer.getByRole("button", { name: /PO-7802/ })).toBeVisible();
  await page.setViewportSize({ width: 390, height: 844 });
  await page.screenshot({
    path: "test-results/phase3-phone.png",
    fullPage: true,
  });
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(390);
  await answer.getByRole("button", { name: /PO-7802/ }).click();
  await expect(
    page.getByRole("heading", { name: "PO revisions" }),
  ).toBeVisible();
  expect(errors).toEqual([]);
});
