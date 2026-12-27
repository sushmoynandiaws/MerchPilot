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
