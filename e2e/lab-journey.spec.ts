import { expect, test } from "@playwright/test";

test("Buyer PO Journey verifies evidence gates and exports all training artifacts", async ({ page }) => {
  test.setTimeout(90000);
  await page.setViewportSize({ width: 390, height: 844 });
  const paths: string[] = [];
  await page.route("**/api/**", async route => {
    paths.push(new URL(route.request().url()).pathname);
    expect((await route.request().allHeaders()).cookie).toBeUndefined();
    await route.continue();
  });
  const verify = () => page.getByRole("button", { name: "Verify and continue" }).click();
  await page.goto("/lab/?journey");
  await expect(page.getByRole("heading", { name: "Buyer PO email" })).toBeVisible();
  await page.getByLabel("Confirmed order quantity", { exact: true }).fill("1100");
  await page.getByLabel("Primary evidence for order quantity", { exact: true }).selectOption("E02 · Issued PO");
  await page.getByLabel("Record 12 March handover as", { exact: true }).selectOption("Requested · confirmation pending");
  await verify();
  await expect(page.getByRole("alert")).toContainText("replacement quantity");
  await expect(page.getByText("0 / 11 steps verified", { exact: true })).toBeVisible();
  await page.getByLabel("Confirmed order quantity", { exact: true }).fill("1200");
  await verify();
  await expect(page.getByRole("heading", { name: "Costing and quote" })).toBeVisible();
  await page.reload();
  await expect(page.getByText("1 / 11 steps verified", { exact: true })).toBeVisible();
  for (const [label, value] of [
    ["Marker length per piece", "1.3625"], ["Purchased fabric", "1684.04"],
    ["Order unit cost", "5.9408"], ["Target FOB", "6.9891"],
  ]) await page.getByLabel(label, { exact: true }).fill(value);
  await page.getByLabel("Buyer quote action", { exact: true }).selectOption("Counter at USD 7.00 · await acceptance");
  await verify();

  await page.getByLabel("Sample approval to record", { exact: true }).selectOption("V2 approved · E05");
  await page.getByLabel("Bulk cutting decision", { exact: true }).selectOption("Wait for material readiness");
  await verify();
  await page.getByLabel("Earliest cutting date", { exact: true }).selectOption("9 March");
  await page.getByLabel("Earliest handover forecast", { exact: true }).selectOption("15 March");
  await page.getByLabel("How to record the delivery change", { exact: true }).selectOption("Keep 12 March request · share 15 March forecast");
  await verify();
  await page.getByLabel("Affected-carton action", { exact: true }).selectOption("Hold C-020 for rework and reinspection");
  await page.getByLabel("QA-cleared quantity", { exact: true }).fill("1140");
  await page.getByLabel("Shipment status after QA", { exact: true }).selectOption("Dispatch 19 cartons");
  await verify();
  await expect(page.getByRole("alert")).toContainText("does not authorize");
  await page.getByLabel("Shipment status after QA", { exact: true }).selectOption("Shipment on hold · partial approval pending");
  await verify();
  await expect(page.getByText(/0 pcs dispatched.*Partial approval pending/)).toBeVisible();

  await page.getByLabel("Release scope to record", { exact: true }).selectOption("Release C-001 to C-019 · keep C-020 on hold");
  for (const [label, value] of [["Actual shipped quantity", "1140"], ["Remaining quantity on hold", "60"], ["Commercial invoice value", "7980.00"]]) {
    await page.getByLabel(label, { exact: true }).fill(value);
  }
  await verify();
  await expect(page.getByRole("heading", { name: "Balance rework" })).toBeVisible();
  await expect(page.getByText(/1,140 pcs shipped.*60 pcs open.*60 pcs on QA hold/)).toBeVisible();
  await page.evaluate(() => {
    const key = "merchpilot-lab/buyer-po-journey";
    const saved = JSON.parse(localStorage.getItem(key) ?? "{}");
    localStorage.setItem(key, JSON.stringify({ ...saved, revision: "buyer-po-journey-v1" }));
  });
  await page.reload();
  await expect(page.getByText("6 / 11 steps verified", { exact: true })).toBeVisible();
  await page.getByLabel("Reworked quantity", { exact: true }).fill("60");
  await page.getByLabel("Status after rework", { exact: true }).selectOption("Release C-020 because rework is complete");
  await verify();
  await expect(page.getByRole("alert")).toContainText("Wait for independent reinspection");
  await page.getByLabel("Status after rework", { exact: true }).selectOption("Keep C-020 on QA hold · await reinspection");
  await verify();

  await page.getByLabel("Balance QA-cleared quantity", { exact: true }).fill("60");
  await page.getByLabel("Status after passing reinspection", { exact: true }).selectOption("Clear QA hold · await buyer approval");
  await verify();
  await expect(page.getByText(/1,140 pcs shipped.*60 pcs open.*0 pcs on QA hold/)).toBeVisible();
  await page.getByLabel("Evidence for balance shipment approval", { exact: true }).selectOption("E13 · Buyer balance approval");
  await page.getByLabel("Buyer-approved balance quantity", { exact: true }).fill("60");
  await page.getByLabel("Status after buyer approval", { exact: true }).selectOption("Approved · await handover evidence");
  await verify();
  await expect(page.getByText(/60 pcs approved for 19 Mar.*handover pending/)).toBeVisible();

  await page.getByLabel("Balance release scope", { exact: true }).selectOption("Dispatch C-020 only");
  await page.getByLabel("Balance shipped quantity", { exact: true }).fill("60");
  await page.getByLabel("Balance commercial invoice value", { exact: true }).fill("420");
  await verify();
  await expect(page.getByText(/Open · final reconciliation pending/)).toBeVisible();
  await page.getByLabel("Total shipped quantity", { exact: true }).fill("1200");
  await page.getByLabel("Open PO balance at close", { exact: true }).fill("0");
  await page.getByLabel("Total invoiced value", { exact: true }).fill("8400");
  await page.getByLabel("PO close decision", { exact: true }).selectOption("Close PO with zero open balance");
  await verify();
  await expect(page.getByRole("heading", { name: "PO closed" })).toBeVisible();
  await expect(page.getByText("11 / 11 steps verified", { exact: true })).toBeVisible();
  await expect(page.locator("dd").filter({ hasText: /1,200 pcs shipped.*0 pcs open.*0 pcs on QA hold.*USD 8,400.00 invoiced/ })).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
  for (const [label, filename] of [
    ["Export Costing Excel", "Costing.xlsx"], ["Export Decision Log CSV", "Decision-Log.csv"], ["Export Daily Report PDF", "Daily-Report.pdf"],
  ]) {
    const [download] = await Promise.all([page.waitForEvent("download"), page.getByRole("button", { name: label }).click()]);
    expect(download.suggestedFilename()).toBe("MerchPilot-Lab-LAB-PO-7810-" + filename);
  }
  expect(paths.length).toBeGreaterThan(8);
  expect(paths.every(path => path.startsWith("/api/lab/journey/"))).toBe(true);
});
