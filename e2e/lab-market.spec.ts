import { test, expect, type Page } from "@playwright/test";

const market = "/lab/market/";
const fx = "https://api.frankfurter.dev/**";

async function add(page: Page, name: string, issued: string, price: string, currency = "USD") {
  await page.getByRole("button", { name: "Add quote" }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByLabel("Supplier").fill(name);
  await dialog.getByLabel("Quote date").fill(issued);
  await dialog.getByLabel("Currency").selectOption(currency);
  await dialog.getByLabel("Unit price").fill(price);
  await dialog.getByRole("button", { name: /temporary quote|Save quote/ }).click();
  await expect(dialog).toBeHidden();
}

test("market history, comparable quotes and manual FX fallback stay separate from ERP", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  const writes: string[] = [];
  page.on("request", (r) => {
    if (r.method() === "POST") writes.push(new URL(r.url()).pathname);
  });
  await page.route(fx, (r) => r.abort());
  await page.goto("/lab/");
  await page.getByRole("link", { name: "Market Intelligence", exact: true }).first().click();
  await expect(page.getByText(/Rate unavailable/)).toBeVisible();
  await page.getByLabel("Base BDT per USD").fill("120");
  await expect(page.locator("#suppliers tbody")).toContainText("$862.50");
  await page.getByLabel("Change threshold percent").fill("1");
  await expect(page.getByText("Threshold reached")).toBeVisible();
  await page.getByRole("button", { name: "Fabric price history" }).click();
  await expect(page.locator(".headline").first()).toContainText("293.16");
  await page.getByText("Price records (5)").click();
  await expect(page.locator("details").first()).toContainText("176.54");
  await page.getByRole("button", { name: "Yarn price tracker" }).click();
  await add(page, "Mill A", "2025-12-10", "3.6");
  await add(page, "Mill A", "2025-11-10", "3");
  await expect(page.locator(".headline").first()).toContainText("+20.00%");
  await add(page, "Mill B", "2025-12-10", "360", "BDT");
  const rows = page.locator("#suppliers tbody tr");
  await expect(rows).toHaveCount(2);
  await expect(rows.first()).toContainText("Mill B");
  await expect(rows.first()).toContainText("$750.00");
  await expect(rows.last()).toContainText("$900.00");
  await page.getByLabel("Scenario BDT per USD").fill("125");
  await expect(page.locator("#impact .notice")).toContainText("+51.67 USD");
  await page.getByLabel("Model Mill A").click();
  await expect(page.locator("#impact .notice")).toContainText("+21.67 USD");
  await expect(page.locator("body")).toHaveJSProperty("scrollWidth", 390);
  expect([...new Set(writes)]).toEqual(["/api/lab/market/compare"]);
  await page.reload();
  await expect(page.getByRole("button", { name: "Add quote" })).toBeEnabled();
  await expect(page.getByLabel("Price source")).toHaveCount(0);
});

test("market saves private fabric quotes and uses the dated reference unless overridden", async ({ page }) => {
  const date = new Date().toISOString().slice(0, 10);
  await page.route(fx, (route) => route.fulfill({ json: [{ date, base: "USD", quote: "BDT", rate: 125 }] }));
  await page.goto(market);
  await expect(page.getByLabel("Base BDT per USD")).toHaveValue("125");
  await page.getByLabel("Base BDT per USD").fill("121");
  await page.getByRole("button", { name: "Use reference rate" }).click();
  await expect(page.getByLabel("Base BDT per USD")).toHaveValue("125");
  await page.getByRole("button", { name: "Lab sign-in" }).click();
  await page.getByRole("button", { name: "Create a Lab account" }).click();
  await page.getByLabel("Lab username").fill("market-" + Date.now());
  await page.getByLabel("Lab password").fill("market-test-only-2027");
  await page.getByRole("button", { name: "Create account" }).click();
  await expect(page.getByText("Private Lab history")).toBeVisible();
  await page.getByRole("button", { name: "Fabric price history" }).click();
  await add(page, "Mill X", "2025-01-05", "300", "BDT");
  await page.reload();
  await expect(page.getByText("Private Lab history")).toBeVisible();
  await page.getByRole("button", { name: "Fabric price history" }).click();
  await expect(page.locator("#suppliers tbody")).toContainText("Mill X");
  await expect(page.locator("#suppliers tbody")).toContainText("$3,600.00");
  await page.getByText("Price records (1)").click();
  page.once("dialog", (d) => d.accept());
  await page.getByRole("button", { name: "Remove 2025-01-05" }).click();
  await expect(page.locator("#suppliers tbody")).toContainText("Historical reference");
  await page.getByRole("button", { name: /Sign out/ }).click();
  await expect(page.getByText(/Guest · temporary/)).toBeVisible();
});
