import { test, expect } from "@playwright/test";
test("Phase 2-4 screens and grounded copilot", async ({ page }) => {
  test.setTimeout(120000);
  await page.goto("/");
  const nav = async (name: string) =>
    page.locator("nav").getByRole("button", { name, exact: true }).click();
  await nav("Procurement");
  await expect(
    page.getByRole("button", { name: "Save Supplier", exact: true }),
  ).toBeVisible();
  await page.locator('.advanced [name="name"]').fill("UI Mill");
  await page.locator('.advanced [name="contact"]').fill("Supplier contact");
  await page.locator('.advanced [name="category"]').fill("Fabric");
  await page
    .getByRole("button", { name: "Save Supplier", exact: true })
    .click();
  await expect(
    page.getByText("Supplier / UI Mill", { exact: false }),
  ).toBeVisible({ timeout: 15000 });
  await nav("Advanced T&A");
  await expect(
    page.getByText("Daily target vs actual", { exact: true }),
  ).toBeVisible();
  await nav("BI Dashboard");
  await expect(
    page.getByText("Factory performance", { exact: true }),
  ).toBeVisible();
  await nav("AI Copilot");
  await page
    .getByRole("textbox", { name: "Question", exact: true })
    .fill("Which orders are at risk?");
  await page.getByRole("button", { name: "Ask Copilot", exact: true }).click();
  await expect(
    page.getByText("Local intent matching", { exact: false }),
  ).toBeVisible({ timeout: 10000 });
  await nav("Mobile QC");
  await expect(page.locator('.merch [name="photo"]')).toHaveAttribute(
    "capture",
    "environment",
  );
  await nav("Partner Portals");
  await expect(
    page.getByText("Partner submission review", { exact: true }),
  ).toBeVisible();
  await nav("Carrier Tracking");
  await expect(
    page.getByText("DCSA Carrier Tracking", { exact: true }),
  ).toBeVisible();
  await nav("Company Workspace");
  await expect(
    page.getByText("Company workspace", { exact: true }),
  ).toBeVisible();
  await page.goto("/?portal=1");
  await expect(
    page.getByText("Partner sign-in", { exact: true }),
  ).toBeVisible();
});

test("ledger posting and warehouse registers are reachable from their modules", async ({
  page,
}) => {
  await page.goto("/");
  await page.getByRole("button", { name: "Account and roles" }).click();
  await page.getByRole("button", { name: /Arif Hasan/ }).click();
  await page
    .locator("nav")
    .getByRole("button", { name: "Commercial & Finance", exact: true })
    .click();
  await page
    .getByRole("button", { name: "General ledger", exact: true })
    .click();
  const journal = page.locator("form").filter({
    has: page.getByRole("heading", { name: "Ledger posting", exact: true }),
  });
  await journal.getByLabel("Reference", { exact: true }).fill("UI-OPENING");
  await journal.getByLabel("Memo", { exact: true }).fill("Opening cash");
  await journal.getByLabel("Currency", { exact: true }).fill("BDT");
  await journal
    .getByRole("combobox", { name: "Account 1", exact: true })
    .selectOption("1010");
  await journal.getByLabel("Debit 1", { exact: true }).fill("250");
  await journal
    .getByRole("combobox", { name: "Account 2", exact: true })
    .selectOption("3100");
  await journal.getByLabel("Credit 2", { exact: true }).fill("250");
  await journal.getByRole("button", { name: "Save journal", exact: true }).click();
  await page
    .getByRole("button", { name: "Account journal", exact: true })
    .click();
  await expect(
    page.getByRole("row").filter({ hasText: "UI-OPENING" }),
  ).toHaveCount(2);
  await page
    .getByRole("button", { name: "Procurement", exact: true })
    .last()
    .click();
  await page
    .getByRole("button", { name: "Warehouse bin", exact: true })
    .click();
  await page.getByLabel(/Location/).fill("MAIN/UI01");
  await page.getByLabel(/^Name/).fill("Browser rack");
  await page
    .getByRole("button", { name: "Save Warehouse bin", exact: true })
    .click();
  await expect(page.getByText(/Warehouse bin \/ Browser rack/)).toBeVisible();
  await page
    .getByRole("button", { name: "Goods receipt", exact: true })
    .click();
  await expect(
    page
      .getByRole("combobox", { name: /^Bin/ })
      .locator("option", { hasText: "MAIN/UI01" }),
  ).toHaveCount(1);
});
