import { test, expect, type Page } from "@playwright/test";

const market = "/lab/market/";
const fx = "https://api.frankfurter.dev/**";
const feed = "**/api/lab/market/feed";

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
  await page.route(feed, (r) => r.abort());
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
  await page.route(feed, (r) => r.fulfill({ status: 503 }));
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

test("market automatically updates the selected item, costing and unread alerts once", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  const date = new Date().toISOString().slice(0, 10);
  const at = Math.floor(Date.now() / 1000);
  const prices = [
    {
      key: "y",
      kind: "Yarn",
      unit: "kg",
      material: "30/1 sample LC",
      currency: "USD",
      source: "Test mill",
      url: "https://example.org",
      status: "current",
      checked: at,
      points: [{ date, value: 3 }],
    },
    {
      key: "f",
      kind: "Fabric",
      unit: "yd",
      material: "Sample retail",
      currency: "BDT",
      source: "Test shop",
      url: "https://example.org",
      status: "current",
      checked: at,
      points: [{ date, value: 360 }],
    },
  ];
  let seq = 0;
  let requests = 0;
  await page.route(fx, (r) => r.fulfill({ json: [{ date, base: "USD", quote: "BDT", rate: 120 }] }));
  await page.route(feed, (r) => {
    requests++;
    const changes = seq ? [{ key: "y", id: seq, value: 3.5, before: 3, date, at }] : [];
    return r.fulfill({ json: { prices, attempt: at, expected: 2, seq, changes } });
  });
  await page.addInitScript(() => {
    Object.defineProperty(window, "Notification", {
      value: class {
        static permission = "default";
        static async requestPermission() {
          return (this.permission = "granted");
        }
        constructor() {
          localStorage.setItem("test.alerts", String(Number(localStorage.getItem("test.alerts")) + 1));
        }
      },
    });
  });
  await page.clock.install();
  await page.goto(market);
  const alerts = page.getByRole("button", { name: /Price alerts/ });
  await expect(page.locator("#suppliers tbody")).toContainText("$750.00");
  await alerts.click();
  await page.getByRole("button", { name: "Enable desktop alerts" }).click();
  await page.getByRole("button", { name: "Close", exact: true }).click();
  prices[0].points[0].value = 3.5;
  seq = 1;
  await page.clock.fastForward(61000);
  await expect(page.getByRole("button", { name: /Price change ·/ })).toContainText("3.00 → 3.50 USD/kg");
  await expect(page.locator("#suppliers tbody")).toContainText("$875.00");
  await expect(alerts).toContainText("1");
  await page.clock.fastForward(61000);
  await expect.poll(() => requests).toBeGreaterThanOrEqual(3);
  await page.reload();
  await expect(alerts).toContainText("1");
  expect(await page.evaluate(() => localStorage.getItem("test.alerts"))).toBe("1");
  await alerts.click();
  await page.getByRole("button", { name: "Mark all read" }).click();
  await page.getByRole("button", { name: "Close", exact: true }).click();
  await page.getByRole("button", { name: "1 yarn · 1 fabric" }).click();
  await page.getByRole("button", { name: /Sample retail/ }).click();
  await expect(page.locator("#suppliers tbody")).toContainText("$4,500.00");
  await expect(page.locator("body")).toHaveJSProperty("scrollWidth", 390);
  await page.reload();
  await expect(page.getByRole("button", { name: "1 yarn · 1 fabric" })).toBeVisible();
  await expect(alerts).not.toContainText("1");
  expect(await page.evaluate(() => localStorage.getItem("test.alerts"))).toBe("1");
});
