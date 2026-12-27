import { test, expect } from "@playwright/test";
test("assistant to reviewer, archived evidence, decision and report", async ({
  page,
}) => {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  const click = (name: string) =>
    page.getByRole("button", { name, exact: true }).click();
  await page.setViewportSize({ width: 1440, height: 1000 });
  await page.goto("/");
  await expect(page).toHaveTitle(
    "MerchPilot · Your AI-Powered Merchandising Partner.",
  );
  await expect(page.locator("aside .brand")).toContainText("MerchPilot");
  await expect(page.locator("aside .brand small")).toHaveText(
    "Your AI-Powered Merchandising Partner.",
  );
  await expect(
    page.getByRole("button", { name: "GC-001", exact: true }),
  ).toBeVisible();
  await page.evaluate(() => document.fonts.ready);
  await page.screenshot({ path: "test-results/preview.png" });
  await click("GC-001");
  await expect(page.getByText(/200 pcs short/).first()).toBeVisible();
  await page.screenshot({ path: "test-results/verification.png" });
  await click("Add evidence");
  await page
    .getByPlaceholder("Paste a source email or load a text PDF")
    .fill("We confirm 1,200 pieces.");
  await click("Suggest fields");
  await expect(page.getByText(/suggestions. Verify/)).toBeVisible();
  await click("Save evidence");
  await expect(page.getByText("Archive missing")).toBeVisible();
  await click("See source");
  await click("Overview");
  await page.getByRole("button", { name: /To archive/ }).click();
  await expect(page.getByLabel("Document status")).toHaveValue("Unarchived");
  await page.getByLabel("Search evidence").fill("1,200 pieces");
  await page.locator("button.issue").filter({ hasText: "GC-001" }).click();
  await click("Archive source");
  await expect(
    page.getByRole("button", { name: "Archive source" }),
  ).toHaveCount(0);
  await click("Verification");
  await expect(page.getByText("Review fields")).toHaveCount(0);
  await click("Account and roles");
  await page.getByRole("button", { name: /Arif Hasan/ }).click();
  await click("Review fields");
  await page
    .getByLabel("Reason / details")
    .fill("Corrected confirmation received");
  await click("Approve selected");
  await expect(page.getByText("All sources reconciled.")).toBeVisible();
  await click("History");
  await expect(page.getByText(/Corrected confirmation received/)).toBeVisible();
  await click("Reports");
  await expect(page.getByText(/GC-003 \/ PO/)).toBeVisible();
  for (let f of ["PDF", "XLSX"]) {
    const [file] = await Promise.all([page.waitForEvent("download"), click(f)]);
    expect(await file.failure()).toBeNull();
  }
  await click("Overview");
  await click("GC-002");
  await page.locator(".tabs").getByText("Production").click();
  await expect(page.getByText("40%", { exact: true })).toBeVisible();
  await click("Inspect");
  await expect(page.getByLabel("Reference", { exact: true })).toHaveValue(
    "2-0",
  );
  expect(errors).toEqual([]);
});
test("phone layout and new PO", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/");
  await expect(page.getByText("Order overview")).toBeVisible();
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(390);
  await page.screenshot({ path: "test-results/mobile.png", fullPage: true });
  await page.getByRole("button", { name: "New order" }).click();
  const form = page.getByRole("dialog");
  await form.getByLabel("PO reference").fill("PO-PHONE");
  for (let k of ["buyer", "factory"])
    await form.locator("select[name=" + k + "]").selectOption({ index: 1 });
  for (let [k, v] of Object.entries({
    color: "Navy",
    qty: "500",
    style: "Shirt",
    price: "4.60",
    delivery: "2028-01-12",
    pack: "0",
    sizes: "S:200, M:300",
  })) {
    await form.locator('input[name="0-' + k + '"]').fill(v);
  }
  await form.getByText("Create order").click();
  await expect(page.getByText("Source comparison")).toBeVisible();
  await expect(page.getByText("Quantity pending")).toBeVisible();
});
