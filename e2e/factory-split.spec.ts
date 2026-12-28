import { expect, test } from "@playwright/test";

test("PO-7801 splits into two independently tracked factory allocations", async ({ page }) => {
  const session = await page.request.post("/api/login", {
    data: { role: "reviewer", password: "" },
    headers: { "X-MerchPilot": "1" },
  });
  expect(session.ok()).toBe(true);
  await page.goto("/#Orders/1/0/Verification");
  await page.getByRole("button", { name: "Factory split", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Factory split" })).toBeVisible();

  await page.getByLabel("Factory 2", { exact: true }).selectOption("Meghna Apparel");
  for (const [index, [qty, small, medium, large]] of [
    [700, 140, 420, 140],
    [500, 100, 300, 100],
  ].entries()) {
    const row = index + 1;
    await page.getByLabel("Pieces for allocation " + row).fill(String(qty));
    await page.getByLabel("S for allocation " + row, { exact: true }).fill(String(small));
    await page.getByLabel("M for allocation " + row, { exact: true }).fill(String(medium));
    await page.getByLabel("L for allocation " + row, { exact: true }).fill(String(large));
  }
  await page.getByLabel("Decision reason").fill("Allocate revised buyer quantity to two factories");
  await page.getByRole("button", { name: "Save factory split" }).click();
  const first = page.getByRole("row", { name: /Delta Knits.*700/ });
  const second = page.getByRole("row", { name: /Meghna Apparel.*500/ });
  await expect(first).toBeVisible();
  await expect(second).toBeVisible();
  await second.getByRole("link", { name: "Inspections" }).click();
  await expect(page).toHaveURL(/Quality%20Control\/1-1/);
  await expect(page.locator("select").filter({ has: page.locator('option[value="1-1"]') })).toHaveValue("1-1");

  await page.goto("/#Orders/1/0/Factory%20split");
  await second.getByRole("link", { name: "Consignments" }).click();
  await expect(page).toHaveURL(/Shipment%20Management\/1-1/);
  await expect(page.locator("select").filter({ has: page.locator('option[value="1-1"]') })).toHaveValue("1-1");
});
