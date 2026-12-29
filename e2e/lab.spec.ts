import { expect, test } from "@playwright/test";

test("T-shirt Lab teaches, resumes, grades and exports without ERP session access", async ({ page, browser, baseURL }) => {
  const login = await page.request.post("/api/login", {
    headers: { "X-MerchPilot": "1" }, data: { role: "assistant", password: "" },
  });
  expect(login.ok()).toBe(true);
  const orders = async () => (await (await page.request.get("/api/data")).json()).orders;
  const before = await orders();
  const labCalls: string[] = [];
  await page.route("**/api/**", async route => {
    labCalls.push(new URL(route.request().url()).pathname);
    expect((await route.request().allHeaders()).cookie).toBeUndefined();
    await route.continue();
  });
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/lab/");
  await expect(page.getByRole("heading", { name: /T-shirt costing/ })).toBeVisible();
  await page.getByText("Worked example", { exact: true }).click();
  await expect(page.getByText(/0.1575 kg\/pc/)).toBeVisible();
  await page.getByRole("link", { name: "Start practice" }).click();
  await page.getByRole("button", { name: "Show hint 1" }).click();
  await expect(page.getByText(/Net consumption হলো/)).toBeVisible();
  await page.getByLabel("Body fabric answer (kg/pc)", { exact: true }).fill("3.024");
  await page.reload();
  await expect(page.getByLabel("Body fabric answer (kg/pc)", { exact: true })).toHaveValue("3.024");
  await page.getByLabel("Order body fabric answer").fill("302.40");
  await page.getByLabel("Total unit cost answer").fill("2.2229");
  await page.getByLabel("Target FOB answer").fill("2.6152");
  await page.getByRole("button", { name: "Check my sheet" }).click();
  await expect(page.getByRole("status").filter({ hasText: "3 / 4" })).toBeVisible();
  await expect(page.getByText(/উত্তরটি kg\/dozen/)).toBeVisible();
  await page.getByLabel("Body fabric answer (kg/pc)", { exact: true }).fill("0.252");
  await page.getByRole("button", { name: "Check my sheet" }).click();
  await expect(page.getByRole("status").filter({ hasText: "4 / 4" })).toBeVisible();
  const [file] = await Promise.all([page.waitForEvent("download"), page.getByRole("button", { name: "Export Excel" }).click()]);
  expect(file.suggestedFilename()).toBe("MerchPilot-Lab-Tshirt-Costing.xlsx");
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
  expect(labCalls.every(path => path.startsWith("/api/lab/"))).toBe(true);
  expect(await orders()).toEqual(before);

  const guest = await browser.newContext({ baseURL });
  try {
    const other = await guest.newPage();
    await other.goto("/lab/");
    await expect(other.getByLabel("Body fabric answer (kg/pc)", { exact: true })).toHaveValue("");
    await page.getByRole("button", { name: "Reset practice" }).click();
    await expect(page.getByLabel("Body fabric answer (kg/pc)", { exact: true })).toHaveValue("");
  } finally {
    await guest.close();
  }
});

test("Lab Phase 2 switches cases, retries a drill and exports the negotiation capstone", async ({ page }) => {
  await page.goto("/lab/?case=hoodie");
  await expect(page.getByRole("heading", { name: /Hoodie costing/ })).toBeVisible();
  await expect(page.locator('[aria-label="Short drills"]').getByRole("button")).toHaveCount(9);
  await expect(page.getByLabel("Zipper net")).toHaveValue("1");
  await page.getByRole("button", { name: "Polo", exact: true }).click();
  await expect(page.getByLabel("Buttons net")).toHaveValue("3");
  await page.getByLabel("Body fabric answer (kg/pc)", { exact: true }).fill("0.252");
  await page.getByRole("button", { name: "Button cost", exact: true }).click();
  await page.getByLabel("First extra trim cost answer").fill("0.15");
  await page.getByRole("button", { name: "Check my sheet" }).click();
  await expect(page.getByRole("status").filter({ hasText: "1 / 1" })).toBeVisible();
  await page.getByRole("button", { name: "Retry with new numbers" }).click();
  await expect(page.getByText("Practice set 2 / 20", { exact: true })).toBeVisible();
  await expect(page.getByLabel("First extra trim cost answer")).toHaveValue("");
  await page.reload();
  await expect(page.getByText("Practice set 2 / 20", { exact: true })).toBeVisible();
  await page.getByLabel("First extra trim cost answer").fill("0.165");
  await page.getByRole("button", { name: "Check my sheet" }).click();
  await expect(page.getByRole("status").filter({ hasText: "1 / 1" })).toBeVisible();
  await page.getByRole("button", { name: "Polo", exact: true }).click();
  await expect(page.getByLabel("Body fabric answer (kg/pc)", { exact: true })).toHaveValue("0.252");

  await page.getByRole("button", { name: "Buyer negotiation", exact: true }).click();
  await page.getByRole("combobox", { name: "Decision", exact: true }).selectOption("counteroffer");
  await page.getByRole("combobox", { name: "Primary reason", exact: true }).selectOption("margin");
  await page.getByLabel("Proposed price").fill("3.04");
  await page.getByLabel("Buyer reply draft").fill("We can offer USD 3.04 for 1,200 pieces at the original specification.");
  const answers = [
    ["BOM material total answer (USD/pc)", "1.5184"], ["Body fabric answer (kg/pc)", "0.252"],
    ["Order body fabric answer (kg)", "302.40"], ["Total unit cost answer (USD/pc)", "2.5784"],
    ["Target FOB answer (USD/pc)", "3.0334"],
  ];
  for (const [label, value] of answers) await page.getByLabel(label, { exact: true }).fill(value);
  await page.getByRole("button", { name: "Check my sheet" }).click();
  await expect(page.getByText(/Counteroffer at full specification.*100\/100/)).toBeVisible();
  const [file] = await Promise.all([page.waitForEvent("download"), page.getByRole("button", { name: "Export Excel" }).click()]);
  expect(file.suggestedFilename()).toBe("MerchPilot-Lab-Buyer-Negotiation-Costing.xlsx");
});
