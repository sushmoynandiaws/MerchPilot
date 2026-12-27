import { test, expect } from "@playwright/test";
test("merchandising navigation and BOM to FOB", async ({ page }) => {
  test.setTimeout(120000);
  await page.goto("/");
  const nav = async (name: string) =>
    page.locator("nav").getByRole("button", { name, exact: true }).click();
  const field = (key: string) => page.locator('.merch [name="' + key + '"]');
  await nav("BOM");
  await field("category").selectOption("Fabric");
  await field("item").fill("Cotton");
  await field("supplier").fill("Mill");
  await field("unit").selectOption("kg");
  await field("consumption").fill("0.5");
  await field("rate").fill("4");
  await page.getByText("Save BOM", { exact: true }).click();
  await expect(page.locator(".merch summary").first()).toContainText("BOM", {
    timeout: 15000,
  });
  await nav("Costing");
  await field("cm").fill("2");
  await field("margin_pct").fill("20");
  await page.getByText("Save Costing", { exact: true }).click();
  await expect(page.locator(".merch details").first()).toContainText("5.0000", {
    timeout: 15000,
  });
  await nav("Factory Sourcing");
  await expect(field("specialization")).toBeVisible();
  await nav("Quality Control");
  await expect(field("measurement")).toBeVisible();
  await nav("Shipment Management");
  await expect(field("consignment")).toBeVisible();
});
test("Phase 1 navigation, commercial proforma and tech-pack editors", async ({
  page,
}) => {
  test.setTimeout(120000);
  await page.goto("/");
  const nav = async (name: string) =>
    page.locator("nav").getByRole("button", { name, exact: true }).click();
  const field = (key: string) => page.locator('.merch [name="' + key + '"]');
  await nav("Commercial & Finance");
  await expect(
    page.getByText("Receivable aging", { exact: true }),
  ).toBeVisible();
  await field("reference").fill("PI-UI-1");
  await field("issued").fill(new Date().toISOString().slice(0, 10));
  await field("valid_until").fill("2099-12-31");
  await field("quantity").fill("1");
  await field("unit_price").fill("5");
  await field("payment_terms").fill("TT");
  await field("incoterm").selectOption("FOB");
  await page
    .getByRole("button", { name: "Save Proforma invoice", exact: true })
    .click();
  await expect(
    page.getByRole("button", { name: "Download invoice PDF", exact: true }),
  ).toBeVisible({ timeout: 15000 });
  await nav("Tech Pack");
  await expect(field("gsm")).toBeVisible();
  await expect(field("point")).toBeVisible();
  await expect(field("consumption")).toBeVisible();
  await page
    .getByRole("button", { name: "Add measurement", exact: true })
    .click();
  await expect(field("point")).toHaveCount(2);
  await nav("Sample Management");
  await expect(field("sample_type")).toBeVisible();
  await expect(page.getByText("Sample tracker", { exact: true })).toBeVisible();
});
