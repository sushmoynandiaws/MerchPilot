import { expect, test } from "@playwright/test";
import { readFile } from "node:fs/promises";

test("Calculator Hub teaches, checks practice and exports without an ERP session", async ({ page }) => {
  const calls: string[] = [];
  page.on("request", (req) => {
    const path = new URL(req.url()).pathname;
    if (path.startsWith("/api/")) calls.push(path);
  });
  await page.goto("/lab/");
  await page.getByRole("link", { name: "Calculator Hub" }).click();
  await expect(page.getByText("56 calculators")).toBeVisible();
  const result = page.locator(".total strong");
  await expect(result).toHaveText("180");
  await page.getByLabel("Sample weight").fill("২.১২");
  await expect(page.getByRole("button", { name: "Excel" })).toBeDisabled();
  await page.locator("form").getByRole("button", { name: "Calculate" }).click();
  await expect(result).toHaveText("212");
  await expect(page.locator(".working").last()).toContainText("2.12 ÷ 0.01");
  for (const [name, ext, head] of [
    ["Excel", "xlsx", "PK"],
    ["PDF", "pdf", "%PDF"],
  ]) {
    const downloading = page.waitForEvent("download");
    await page.getByRole("button", { name }).click();
    const file = await downloading;
    expect(file.suggestedFilename()).toBe("MerchPilot-gsm." + ext);
    expect((await readFile(await file.path())).toString("ascii", 0, head.length)).toBe(head);
  }
  await page.getByRole("button", { name: "Practice", exact: true }).click();
  await expect(result).toHaveText("—");
  await expect(page.getByRole("button", { name: "PDF" })).toBeDisabled();
  const answer = page.getByLabel("Your answer");
  await answer.fill("4");
  await page.getByText("Check answer").click();
  await expect(page.getByRole("status")).toContainText("Try again");
  await expect(page.locator(".step")).toHaveCount(2);
  await expect(page.locator(".working")).toHaveCount(0);
  await answer.fill("198");
  await page.getByText("Check answer").click();
  await expect(page.getByRole("status")).toContainText("Correct");
  await page.getByText("Next problem").click();
  await expect(answer).toHaveValue("");
  await page.getByText("Show solution").click();
  await expect(result).toHaveText("163.6364");
  await page.getByRole("group", { name: "Mode" }).getByText("Calculate").click();
  await expect(result).toHaveText("212");
  await page.getByRole("searchbox").fill("FOB target");
  await page.getByRole("link", { name: "FOB target price" }).click();
  await page.getByLabel("Target margin").fill("97");
  await page.locator("form .primary").click();
  await expect(page.getByRole("alert")).toContainText("0<D");
  await page.setViewportSize({ width: 360, height: 800 });
  await page.getByText("বাংলা", { exact: true }).click();
  await page.locator(".browse").click();
  await page.getByRole("searchbox").fill("রিওয়ার্ক");
  await page.getByRole("link", { name: "রিওয়ার্কের খরচ" }).click();
  await expect(result).toHaveText("30");
  await expect(page).toHaveURL(/#rework$/);
  await expect(page.locator("h2")).toHaveText("রিওয়ার্কের খরচ");
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  expect(calls.every((p) => p.startsWith("/api/lab/"))).toBe(true);
});
