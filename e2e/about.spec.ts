import { expect, test } from "@playwright/test";

test("public tour, example, workbook and language switch work without ERP data", async ({
  page,
}) => {
  const requests: string[] = [];
  const errors: string[] = [];
  page.on("request", (request) => {
    if (request.url().includes("/api/") || request.method() !== "GET")
      requests.push(request.url());
  });
  page.on("pageerror", (e) => errors.push(e.message));
  await page.goto("/about/");
  await page.getByRole("link", { name: "Take a tour" }).click();
  const views = page.locator(".view");
  for (let i = 0; i < 4; i++) {
    await views.nth(i).click();
    await expect(page.locator("#screens img:visible")).toHaveCount(1);
    await page.locator("#screens").click();
    await expect(page.locator("#viewer")).toBeVisible();
    await expect
      .poll(() =>
        page
          .locator("#viewer img")
          .evaluate((img) => (img as HTMLImageElement).naturalWidth),
      )
      .toBeGreaterThan(1000);
    await page.keyboard.press("Escape");
  }
  await page.locator(".ticket").click();
  for (const title of [
    "Draft to the factory",
    "Ready for review",
    "1,200 pieces approved",
    "Quantity mismatch",
  ]) {
    await page.locator("#next").click();
    await expect(page.getByRole("heading", { name: title })).toBeVisible();
  }
  const downloading = page.waitForEvent("download");
  await page.locator("[download]").click();
  expect((await downloading).suggestedFilename()).toBe(
    "MerchPilot-practice.xlsx",
  );
  await page.locator("summary").first().click();
  await expect(page.locator("details p").first()).toBeVisible();
  // Verify BDT monthly/annual pricing switcher in EN and বাংলা
  await expect(page.locator(".plan-featured .price")).toHaveText("৳5,999");
  await page.locator('.bill-btn[data-cycle="annual"]').click();
  await expect(page.locator(".plan-featured .price")).toHaveText("৳4,999");
  await expect(page.locator(".compare-table .col-featured").first()).toContainText("৳4,999/mo");
  await page.setViewportSize({ width: 360, height: 780 });
  await page.locator(".language").click();
  await page.reload();
  await expect(page.locator("html")).toHaveAttribute("lang", "bn");
  await expect(page.locator(".plan-featured .price")).toHaveText("৳৫,৯৯৯");
  await page.locator('.bill-btn[data-cycle="annual"]').click();
  await expect(page.locator(".plan-featured .price")).toHaveText("৳৪,৯৯৯");
  await page.locator(".toggle").click();
  await page.locator('nav a[href="#tour"]').click();
  await expect(page.locator("nav")).toBeHidden();
  await expect(page.locator("h1")).toContainText("নিয়ন্ত্রণে");
  for (const width of [320, 375, 430, 768, 1024, 1440]) {
    await page.setViewportSize({ width, height: 820 });
    expect(
      await page.evaluate(() => document.documentElement.scrollWidth),
    ).toBeLessThanOrEqual(width);
  }
  await page.locator(".language").click();
  await expect(page.locator("html")).toHaveAttribute("lang", "en");
  expect(requests).toEqual([]);
  expect(errors).toEqual([]);
});

test("login requires an explicit choice and preserves existing sessions", async ({
  page,
}) => {
  await page.goto("/about/");
  await page.locator(".hero .login").click();
  await expect(page.getByRole("heading", { name: "Sign in" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Demo as Reporting assistant" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Demo as Manager" })).toBeVisible();
  await page.getByRole("button", { name: "Demo as Merchandiser" }).click();
  await expect(
    page.getByRole("heading", { name: "Order overview" }),
  ).toBeVisible();
  await expect(page).toHaveURL("/");
  await page.locator("aside .brand").click();
  await page.locator("header .login").click();
  await expect(page.locator(".login")).toContainText("Arif Hasan");
  await page.getByRole("button", { name: "Continue to workspace" }).click();
  await expect(
    page.getByRole("heading", { name: "Order overview" }),
  ).toBeVisible();
});
