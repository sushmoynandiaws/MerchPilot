import { test, expect } from "@playwright/test";

test("pending mail links Orders to a reviewed reply without sending", async ({
  page,
}) => {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  const button = (name: string) =>
    page.getByRole("button", { name, exact: true });
  await page.setViewportSize({ width: 1440, height: 980 });
  await page.goto("/#Mailbox");
  await button("Load sample mail").click();
  await expect(page.getByText("Incoming changes")).toBeVisible();
  await page.locator(".reader details summary").first().click();
  await expect(page.locator(".reader details").first()).toContainText(
    "We confirm 1,200 pieces.",
  );
  await page.locator(".reader details summary").first().click();
  await page
    .locator(".reader")
    .screenshot({ path: "test-results/phase1-mail.png" });
  await page
    .locator(".reader")
    .getByRole("button", { name: /GC-001/ })
    .first()
    .click();
  await expect(page.getByText("Incoming changes")).toBeVisible();
  await page
    .getByRole("button", { name: /^Review #/ })
    .first()
    .click();
  await button("Smart reply").click();
  const dialog = page.getByRole("dialog");
  await expect(dialog).toContainText("Smart reply");
  await expect(dialog.getByLabel("Recipient")).toHaveValue(
    "factory1@example.test",
  );
  await expect(dialog.getByLabel("Recipient")).toHaveAttribute("readonly", "");
  await expect(
    dialog.getByRole("textbox", { name: "Message", exact: true }),
  ).toHaveValue(/PO-7801/);
  await dialog.screenshot({ path: "test-results/phase1-reply.png" });
  await button("Queue for approval").click();
  await expect(dialog).toHaveCount(0);
  await button("Email drafts").click();
  const row = page.getByRole("row").filter({ hasText: "Re: PO-7801" });
  await expect(row).toContainText("Pending");
  await row.getByRole("button", { name: "Review" }).click();
  await dialog.getByRole("button", { name: /Review source/ }).click();
  await expect(button("Smart reply")).toBeVisible();
  await page.setViewportSize({ width: 390, height: 844 });
  await expect(page.getByText("Incoming changes")).toBeVisible();
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(390);
  const table = page.locator(".mail-review .scroll");
  expect(await table.evaluate((el) => el.scrollWidth <= el.clientWidth)).toBe(
    true,
  );
  await page
    .locator(".reader")
    .screenshot({ path: "test-results/phase1-mobile.png" });
  expect(errors).toEqual([]);
});
