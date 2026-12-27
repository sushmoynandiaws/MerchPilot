import { test, expect } from "@playwright/test";

test("partner history, quality report and movement export work through Management", async ({
  page,
}) => {
  await page.goto("/");
  const nav = (name: string) =>
    page.locator("nav").getByRole("button", { name, exact: true });
  await nav("Partners").click();
  await page.getByRole("button", { name: "Add partner", exact: true }).click();
  const modal = page.getByRole("dialog");
  await modal.getByLabel("Name", { exact: true }).fill("Browser Partner");
  await modal.getByRole("button", { name: /save/i }).click();
  const row = page.getByRole("row").filter({ hasText: "Browser Partner" });
  await expect(row).toBeVisible();
  await page.getByRole("button", { name: "Account and roles" }).click();
  await page.getByRole("button", { name: /Arif Hasan/ }).click();
  await expect(page.getByRole("button", { name: "Account and roles" })).toContainText("Arif Hasan");
  await row.getByRole("button", { name: "Details" }).click();
  await modal.getByLabel("Code", { exact: true }).fill("BP-25");
  await modal.getByLabel("Reason for change").fill("Verified customer profile");
  await modal.getByRole("button", { name: "Save partner" }).click();
  await expect(row).toContainText("BP-25");
  await row.getByRole("button", { name: "Details" }).click();
  await expect(modal.getByText(/Verified customer profile/)).toBeVisible();
  await modal
    .getByRole("combobox", { name: "Partner to keep" })
    .selectOption({ label: "Northline" });
  await modal.getByLabel("Merge reason").fill("Duplicate browser customer");
  await modal.getByRole("button", { name: "Preview merge" }).click();
  await expect(modal.getByText(/Browser Partner → Northline/)).toBeVisible();
  await modal.getByRole("button", { name: "Confirm merge" }).click();
  await expect(row).toContainText("Merged");
  await row.getByRole("button", { name: "Open retained partner" }).click();
  await expect(
    page.getByRole("row").filter({ hasText: "Northline" }),
  ).toBeVisible();
  await nav("Data quality").click();
  await page
    .getByRole("button", { name: "Exception report", exact: true })
    .click();
  await expect(page.getByLabel("Report type")).toHaveValue("Data exceptions");
  await page.getByLabel("Report type").selectOption("Production movements");
  await expect(
    page.getByRole("columnheader", { name: "Date", exact: true }),
  ).toBeVisible();
  const [download] = await Promise.all([
    page.waitForEvent("download"),
    page.getByRole("button", { name: "CSV", exact: true }).click(),
  ]);
  expect(await download.failure()).toBeNull();
});
