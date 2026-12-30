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
  await expect(page.getByText("0 / 6 steps verified", { exact: true })).toBeVisible();
  await page.getByLabel("Confirmed order quantity", { exact: true }).fill("1200");
  await verify();
  await expect(page.getByRole("heading", { name: "Costing and quote" })).toBeVisible();
  await page.reload();
  await expect(page.getByText("1 / 6 steps verified", { exact: true })).toBeVisible();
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
  await expect(page.getByRole("heading", { name: "Journey complete" })).toBeVisible();
  await expect(page.getByText(/1,140 pcs shipped.*USD 7,980.00.*60 pcs open/)).toBeVisible();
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
