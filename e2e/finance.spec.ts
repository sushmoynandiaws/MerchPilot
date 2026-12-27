import { test, expect } from "@playwright/test";

test("financial operations connect the ledger to FX, tax and bank statements", async ({
  page,
}) => {
  await page.goto("/");
  await page.getByRole("button", { name: "Account and roles" }).click();
  await page.getByRole("button", { name: /Maya Karim/ }).click();
  await page
    .locator("nav")
    .getByRole("button", { name: "Commercial & Finance", exact: true })
    .click();
  await page
    .getByRole("button", { name: "General ledger", exact: true })
    .click();
  await page
    .getByRole("button", { name: "FX, tax & bank feeds", exact: true })
    .click();
  const fx = page.locator("form").filter({
    has: page.getByRole("heading", { name: "FX rate", exact: true }),
  });
  await fx.locator('[name="currency"]').fill("USD");
  await fx.locator('[name="rate"]').fill("120");
  await fx.locator('[name="reference"]').fill("Browser rate");
  await fx.getByRole("button", { name: "Save fx rate" }).click();
  await expect(
    page.getByRole("row").filter({ hasText: "Browser rate" }),
  ).toBeVisible();
  await page.getByRole("button", { name: "Tax filings", exact: true }).click();
  await expect(page.getByText(/Filing worksheet/)).toBeVisible();
  await page.getByRole("button", { name: "Bank feeds", exact: true }).click();
  await expect(
    page.getByRole("heading", { name: "Statement transactions" }),
  ).toBeVisible();
  await expect(
    page.getByRole("button", { name: "Save bank import" }),
  ).toBeVisible();
});
