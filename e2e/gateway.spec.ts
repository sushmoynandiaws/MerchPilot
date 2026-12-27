import { test, expect } from "@playwright/test";

test("gateway usage filters, backup prompt and mobile layout", async ({
  page,
}) => {
  const session = await page.request.post("/api/login", {
    headers: { "X-Merchpilot": "1" },
    data: { role: "manager" },
  });
  const identity = await session.json();
  expect(identity.demo).toBe(true);
  await page.route("**/api/session", (r) =>
    r.fulfill({ json: { ...identity, demo: false } }),
  );
  const items = ["gemini-flash", "gpt-small", "gemini-lite"].map(
    (model, i) => ({
      id: String(i),
      model,
      provider: i === 1 ? "OpenAI" : "Gemini",
      label: ["Production", "Backup", "Documents"][i],
      masked: "test…000" + i,
      verified: new Date().toISOString(),
      lastCheck: new Date().toISOString(),
      outcome: i === 2 ? "HTTP 429" : "OK",
      ms: 200 + i * 100,
      inFlight: 0,
      cooldown: i === 2 ? 20 : 0,
      base: i === 1 ? "https://api.openai.com/v1" : "",
    }),
  );
  await page.route(/\/api\/gateway\?days=/, (r) =>
    r.fulfill({
      json: {
        days: Number(new URL(r.request().url()).searchParams.get("days")),
        providers: { OpenAI: "", Gemini: "" },
        items,
        activity: [],
        totals: items.map(({ id, provider, model }) => ({
          route: id,
          model,
          provider,
          tokens: 100,
          messages: 1,
          attempts: 1,
          reported: 1,
        })),
      },
    }),
  );
  const calls: boolean[] = [];
  await page.route("**/api/gateway/benchmark", (r) => {
    calls.push(r.request().postDataJSON().skip);
    return r.fulfill({
      json: {
        reply: "Ready",
        mode: "OpenAI / gpt-small · backup",
        ms: 318,
        attempts: [{ ...items[1], result: "OK", tokens: 18 }],
      },
    });
  });
  await page.setViewportSize({ width: 1536, height: 940 });
  await page.goto("/#AI%20gateway");
  await expect(page.locator(".gw-vault")).toBeVisible();
  await expect(page.locator(".gw-stats")).toContainText("300 tokens");
  await page.getByRole("button", { name: "Test fallback route" }).click();
  await expect(page.locator(".gw-test pre")).toHaveText("Ready");
  expect(calls).toEqual([true]);
  await page.getByLabel("Skip primary for this test").uncheck();
  await page.getByLabel("Prompt input").press("Control+Enter");
  await expect.poll(() => calls.length).toBe(2);
  expect(calls).toEqual([true, false]);
  await page
    .locator(".gateway")
    .screenshot({ path: "test-results/routes.png" });
  await page.getByLabel("Activity range").selectOption("7");
  await expect(page.locator(".gw-stats")).toContainText("7 days");
  await page.locator(".gw-select summary").click();
  await page.getByRole("checkbox", { name: "gpt-small" }).check();
  await expect(page.locator(".gw-stats")).toContainText("100 tokens");
  await page.getByLabel("Search provider or model").fill("OpenAI");
  await expect(page.locator(".gw-vault tbody tr")).toHaveCount(1);
  await expect(page.locator(".gw-hierarchy article")).toHaveCount(3);
  await page.setViewportSize({ width: 390, height: 844 });
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(390);
});
