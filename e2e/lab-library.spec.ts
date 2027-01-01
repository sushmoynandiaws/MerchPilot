import { expect, test } from "@playwright/test";
import { catalog, groups, normalize, searchable, timeCard, type StyleCard } from "../src/library-data";

test("Library specifications, related cases and Studio minutes are consistent", async ({ request }) => {
  const response = await request.get("/api/lab/studio");
  expect(response.ok()).toBeTruthy();
  const styles: StyleCard[] = await response.json();
  const data = { ...catalog, smv: styles.map(timeCard) };
  expect(groups.map((g) => data[g].length)).toEqual([512, 260, 108, 312, 216, 320]);
  const all = Object.values(data).flat();
  expect(new Set(all.map((c) => c.id)).size).toBe(all.length);
  for (const section of groups) {
    const cards = data[section];
    expect(new Set(cards.map((c) => c.name + "|" + c.variant)).size).toBe(cards.length);
    expect(cards.every((c) => Object.values(c.facts).every(Boolean))).toBeTruthy();
    expect(new Set(cards.map((c) => Object.keys(c.facts).join())).size).toBe(1);
  }
  const defects = new Set(data.defects.map((c) => c.name));
  expect(
    data.fabrics.every(
      (c) =>
        c.tile! >= 0 &&
        c.tile! < 16 &&
        c.gsm! > 0 &&
        defects.has(c.issue!) &&
        c.facts["Price source"].includes("2027") &&
        c.facts["Sample price"].includes(c.group === "Knit" ? "/ kg" : "/ m"),
    ),
  ).toBeTruthy();
  expect(
    data.smv.every(
      (card, i) =>
        card.template === styles[i].id &&
        card.facts["Making cost"] ===
          "$" +
            ((styles[i].defaults.smv * styles[i].defaults.cpm) / (styles[i].defaults.efficiency / 100)).toFixed(
              4,
            ) +
            " / pc",
    ),
  ).toBeTruthy();
  expect(normalize("পিকে ২২০")).toBe("pique 220");
  expect(searchable(data.fabrics[1])).toContain("pique");
});

test("Library filters, bookmarks, comparison, QC and Studio work without ERP access", async ({
  page,
  browser,
}) => {
  const calls: string[] = [];
  page.on("request", (r) => {
    const url = new URL(r.url());
    if (url.pathname.startsWith("/api/")) calls.push(url.pathname);
  });
  test.setTimeout(75000);
  await page.goto("/lab/");
  await page.getByRole("link", { name: "Knowledge Library" }).click();
  calls.length = 0;
  await expect(page.getByText("512 fabric specifications")).toBeVisible();
  const cards = page.locator("article");
  const dialog = page.getByRole("dialog");
  const choose = (name: string) => page.getByRole("button", { name, exact: true }).click();
  const section = (text: string) => page.locator(".sections button").filter({ hasText: text }).click();
  const search = page.getByLabel("Search references");
  await expect(cards).toHaveCount(12);
  await choose("Next page");
  await expect(page.getByText("Page 2 of 43")).toBeVisible();
  await search.fill("ডেনিম ৩০০");
  await expect(cards).toHaveCount(8);
  await page.getByLabel("Material", { exact: true }).selectOption("Cotton");
  await expect(cards).toHaveCount(1);
  await cards.first().getByRole("button").click();
  await page.reload();
  await page.getByRole("button", { name: /Saved in Fabrics/ }).click();
  await expect(cards).toHaveCount(1);
  await cards.first().getByRole("link").click();
  await expect(dialog).toContainText("1 Jan 2027");
  await expect(dialog).toContainText("3/1 warp-faced");
  const second = await browser.newPage();
  try {
    await second.goto(page.url());
    await expect(second.getByRole("dialog")).toContainText("Denim");
    await second.keyboard.press("Escape");
    await expect(second.getByRole("button", { name: /Saved in Fabrics/ })).toContainText("0");
  } finally {
    await second.close();
  }
  await choose("Inspect Skew");
  await expect(cards).toHaveCount(5);
  await cards.first().getByRole("link").click();
  await expect(dialog).toContainText("Possible cause");
  await page.keyboard.press("Escape");
  await section("Printing");
  await page.getByLabel("Reference type").selectOption("Direct to film (DTF)");
  await expect(cards).toHaveCount(10);
  await cards.first().getByRole("link").click();
  await expect(dialog).toContainText("edge lift");
  await choose("Close details");
  await section("Washes");
  await page.getByLabel("Reference type").selectOption("Stone wash");
  await expect(cards).toHaveCount(6);
  await section("Trims");
  await search.fill("no-such-match");
  await expect(page.getByText("No matches")).toBeVisible();
  await choose("Reset");
  for (const width of [320, 390, 768, 1024, 1366]) {
    await page.setViewportSize({ width, height: 800 });
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  }
  await page.setViewportSize({ width: 360, height: 760 });
  for (let i = 0; i < 3; i++) await cards.nth(i).getByRole("checkbox").check();
  await expect(cards.nth(3).getByRole("checkbox")).toBeDisabled();
  await choose("Compare 3");
  await expect(dialog.locator("thead th")).toHaveCount(4);
  await expect(dialog).toContainText("Diameter");
  await page.keyboard.press("Escape");
  await choose("Clear");
  await section("Garment SMV");
  await search.fill("KN04-2");
  await expect(cards).toHaveCount(1);
  await cards.first().getByRole("link").click();
  await expect(dialog).toContainText("16.5 min / pc");
  expect(calls.every((path) => path === "/api/lab/studio")).toBe(true);
  await dialog.getByRole("link", { name: "Open in Costing Studio" }).click();
  await expect(page.locator(".style-head")).toContainText("KN04-2");
  await expect(page.locator(".style-head")).toContainText("Polo shirt");
  await expect(page.getByTestId("studio-fob")).toHaveText("$5.2286");
});

test("Static material references remain usable if Studio is unavailable", async ({ page }) => {
  await page.route("**/api/lab/studio", (route) => route.abort(), { times: 1 });
  await page.goto("/lab/library/#smv");
  await expect(page.getByRole("alert")).toContainText("Could not load");
  await page.getByRole("button", { name: /Fabrics 512/ }).click();
  await expect(page.locator("article")).toHaveCount(12);
  await page.locator(".sections button").filter({ hasText: "Garment SMV" }).click();
  await page.getByRole("button", { name: "Try again" }).click();
  await expect(page.getByText("216 time estimates")).toBeVisible();
});
