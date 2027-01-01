import { test, expect } from "@playwright/test";
import { randomBytes } from "node:crypto";
import { readFile } from "node:fs/promises";

test("Studio costs a brief, imports Excel, compares snapshots and revokes buyer access", async ({
  page,
  browser,
}) => {
  test.setTimeout(75000);
  const handle = "studio-" + randomBytes(6).toString("hex");
  const password = randomBytes(24).toString("hex");
  const button = (name: string) => page.getByRole("button", { name, exact: true });
  const nav = (name: string) => page.locator(".studio-nav button").filter({ hasText: name });
  const calls: string[] = [];
  page.on("request", (req) => {
    const path = new URL(req.url()).pathname;
    if (path.startsWith("/api/")) calls.push(path);
  });
  page.on("dialog", async (d) => {
    await d.accept();
  });
  const buyer = await browser.newPage({ viewport: { width: 360, height: 820 } });
  let registered = false;
  try {
    await page.goto("/lab/");
    await page.getByRole("link", { name: "Costing Studio" }).click();
    const fob = page.getByTestId("studio-fob");
    await expect(fob).toHaveText("$2.8353");
    await button("Supplier B").click();
    await expect(fob).toHaveText("$3.6686");
    await nav("Templates").click();
    await expect(page.locator(".template-card")).toHaveCount(216);
    await page.getByLabel("Search templates").fill("woven poplin");
    await page.locator(".template-card").filter({ hasText: "Classic woven shirt" }).click();
    await expect(page.getByLabel("Usable width")).toHaveValue("145");
    const downloaded = page.waitForEvent("download");
    await button("Export Excel").click();
    const buffer = await readFile(await (await downloaded).path());
    await nav("AI costing").click();
    await button("Use example").click();
    await button("Estimate cost").click();
    await page.getByRole("button", { name: "Use draft" }).first().click();
    await expect(page.getByLabel("Quantity", { exact: true })).toHaveValue("2000");
    await button("Import Excel").click();
    await page
      .getByLabel("Studio workbook")
      .setInputFiles({
        name: "cost.xlsx",
        mimeType: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        buffer,
      });
    await button("Apply import").click();
    await expect(page.getByLabel("Usable width")).toHaveValue("145");
    await button("Sign in to save").click();
    await button("Create a Lab account").click();
    await page.getByLabel("Lab username").fill(handle);
    await page.getByLabel("Lab password").fill(password);
    await button("Create account").click();
    await expect(button("Save revision")).toBeVisible();
    registered = true;
    const initial = await fob.innerText();
    await page.getByLabel("Revision note").fill("PRIVATE margin negotiation");
    await button("Save revision").click();
    await expect(page.getByRole("status")).toContainText("R1");
    await page.getByLabel("Target margin").fill("20");
    await expect(fob).not.toHaveText(initial);
    await button("Save revision").click();
    await expect(page.getByRole("status")).toContainText("R2");
    await nav("Revisions").click();
    await expect(page.locator(".comparison")).toContainText("Target margin");
    await expect(page.locator(".comparison")).toContainText("8.00");
    await page.setViewportSize({ width: 360, height: 800 });
    await button("Buyer link").last().click();
    await button("Create buyer link").click();
    const input = page.getByLabel("Buyer URL");
    await expect(input).toBeVisible();
    const url = await input.inputValue();
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
    await buyer.goto(url);
    await expect(buyer.locator("main")).toContainText("Revision 1");
    await expect(buyer.locator("main")).toContainText(initial.slice(1));
    await expect(buyer.locator("main")).not.toContainText(/PRIVATE|margin|Supplier|cost per minute/);
    expect(await buyer.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
    await button("Revoke").click();
    await expect(button("Revoke")).toHaveCount(0);
    await buyer.reload();
    await expect(buyer.getByRole("alert")).toContainText("withdrawn");
    expect(calls.every((p) => p.startsWith("/api/lab/"))).toBe(true);
  } finally {
    await buyer.close();
    if (registered) {
      const del = await page.request.post("/api/lab/learning/delete-account", {
        data: { password },
        headers: { "X-MerchPilot": "1" },
      });
      expect(del.ok()).toBe(true);
    }
  }
});
