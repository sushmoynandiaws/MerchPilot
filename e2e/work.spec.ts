import { test, expect } from "@playwright/test";
test("pre-order conversion, calendar, quality, follow-up, brief and assistant", async ({
  page,
}) => {
  test.setTimeout(100000);
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  const click = async (name: string) =>
    page
      .getByRole("button", { name, exact: true })
      .first()
      .click({ timeout: 7000 });
  const tab = async (name: string) =>
    page
      .locator("nav")
      .getByRole("button", { name, exact: true })
      .click({ timeout: 7000 });
  const field = (name: string) => page.locator('dialog [name="' + name + '"]');
  const modal = page.getByRole("dialog");
  await page.setViewportSize({ width: 1440, height: 950 });
  await page.goto("/");
  await page.getByTitle("Review notifications").click();
  await expect(page.getByRole("dialog")).toContainText("milestones due");
  await click("Close");
  await tab("Inquiries");
  const monitor = await page.context().newPage();
  await monitor.goto("/#Follow-ups");
  await expect(
    monitor.getByText("Open actions", { exact: true }),
  ).toBeVisible();
  await page.bringToFront();
  await click("New inquiry");
  await field("buyer").selectOption({ label: "Northline" });
  await field("style").fill("Test jacket");
  await field("color").fill("Green");
  await field("qty").fill("135");
  await field("factory").selectOption({ label: "Delta Knits" });
  await field("quote").fill("3.25");
  await field("agreed").fill("4.50");
  await field("delivery").fill("2028-12-01");
  await field("stage").selectOption("Negotiation");
  await click("Save inquiry");
  await expect(modal).toHaveCount(0);
  await monitor.bringToFront();
  const action = monitor
    .getByRole("row")
    .filter({ hasText: "Negotiation · Test jacket" });
  await expect(action).toBeVisible({ timeout: 10000 });
  await action.getByRole("button", { name: "Inquiry", exact: true }).click();
  await expect(monitor.locator('dialog [name="style"]')).toHaveValue(
    "Test jacket",
  );
  await monitor.getByRole("button", { name: "Close", exact: true }).click();
  await monitor.goto("/#Follow-ups");
  await expect(action).toBeVisible();
  await page.bringToFront();
  await click("Convert");
  await field("ref").fill("BROWSER-2028");
  await field("proof").fill(
    "Buyer confirms the agreed style and requested quantity.",
  );
  await click("Create purchase order");
  await expect(
    page.getByText(/BROWSER-2028 · Northline/).first(),
  ).toBeVisible();
  await monitor.bringToFront();
  await expect(action).toHaveCount(0, { timeout: 10000 });
  await monitor.close();
  await page.bringToFront();
  await expect(page.getByRole("button", { name: /^IN-\d+$/ })).toBeVisible();
  await click("Line plan");
  await expect(page.getByText(/Plan for BROWSER-2028/)).toBeVisible();
  await click("Show all orders");
  await click("Edit plan");
  await field("owner").fill("Hannan");
  await click("Save plan");
  await expect(modal).toHaveCount(0);
  await expect(page.getByText("Hannan").first()).toBeVisible();
  await click("Week");
  await expect(page.locator(".week")).toBeVisible();
  await tab("Data quality");
  await click("Conflict");
  await expect(page.getByText("Size total mismatch").first()).toBeVisible();
  await expect(page.getByRole("status")).toHaveCount(0);
  await page.screenshot({ path: "test-results/quality.png" });
  await tab("Excel import");
  await expect(page.getByText("Download template")).toBeVisible();
  await tab("Follow-ups");
  await click("Draft");
  await field("recipient").fill("buyer@example.test");
  await click("Queue for approval");
  await expect(modal).toHaveCount(0);
  await click("Email drafts");
  await expect(page.getByText("buyer@example.test")).toBeVisible();
  await tab("Report automation");
  await click("Generate weekly");
  await expect(page.getByRole("link", { name: "XLSX" }).first()).toBeVisible();
  await tab("AI assistant");
  await click("Analyse message");
  await expect(page.getByText("Outstanding checks")).toBeVisible();
  await tab("Security");
  await expect(page.getByText("Authenticator app")).toBeVisible();
  await tab("Follow-ups");
  await expect(page.getByText("Open actions")).toBeVisible();
  await page.evaluate(() => window.scrollTo(0, 0));
  await expect(page.getByRole("status")).toHaveCount(0);
  await expect(page.locator(".work tbody tr").first()).toBeVisible();
  await page.screenshot({ path: "test-results/follow.png" });
  await page.setViewportSize({ width: 390, height: 844 });
  for (const t of [
    "Data quality",
    "Inquiries",
    "T&A calendar",
    "Report automation",
    "AI assistant",
    "Excel import",
    "Follow-ups",
    "Security",
  ]) {
    await click("Open menu");
    await tab(t);
    await expect(page.locator("h1")).toHaveText(t);
    await expect(page.locator(".work .card").first()).toBeVisible();
    expect(
      await page.evaluate(() => document.documentElement.scrollWidth),
      t,
    ).toBeLessThanOrEqual(390);
  }
  expect(errors).toEqual([]);
});
