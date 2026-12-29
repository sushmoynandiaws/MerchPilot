import { expect, test } from "@playwright/test";

test.use({ baseURL: "http://127.0.0.1:8137" });

test("Lab cohort enrollment, anonymous learner activity and manager results", async ({ page, browser, baseURL }) => {
  const headers = { "X-MerchPilot": "1" };
  const api = "/api/admin/lab-pilot";
  const password = "LabPilotManager-!234";
  expect((await page.request.post("/api/login", {
    headers, data: { role: "manager", password: "" },
  })).ok()).toBe(true);
  expect((await page.request.post("/api/secure", { headers, data: {
    manager: password, reviewer: "LabPilotReviewer-!234", assistant: "LabPilotAssistant-!234",
  } })).ok()).toBe(true);
  expect((await page.request.post("/api/login", {
    headers, data: { role: "manager", password },
  })).ok()).toBe(true);
  await page.goto("/lab/?pilot-admin");
  await page.getByLabel("Cohort name").fill("Browser pilot cohort");
  await page.getByLabel("Seats", { exact: true }).fill("2");
  await page.getByRole("button", { name: "Create cohort" }).click();
  await page.getByRole("button", { name: "Generate invites" }).click();
  const invite = await page.getByLabel(/New invite codes/).inputValue();
  expect(invite.length).toBe(24);

  const visitor = await browser.newContext({ baseURL });
  try {
    expect((await visitor.request.get(api)).status()).toBe(401);
    const learner = await visitor.newPage();
    const learnerPaths: string[] = [];
    await learner.route("**/api/**", async route => {
      learnerPaths.push(new URL(route.request().url()).pathname);
      expect((await route.request().allHeaders()).cookie).toBeUndefined();
      await route.continue();
    });
    await learner.goto("/lab/");
    await learner.getByLabel("Pilot invite code").fill(invite);
    await learner.getByRole("checkbox", { name: /Anonymous pilot metrics/ }).check();
    await learner.getByRole("button", { name: "Join closed pilot" }).click();
    await expect(learner.getByRole("status").filter({ hasText: "Browser pilot cohort" })).toBeVisible();

    await learner.getByLabel("Body fabric answer (kg/pc)", { exact: true }).fill("0.252");
    await learner.getByLabel("Order body fabric answer").fill("302.40");
    await learner.getByLabel("Total unit cost answer").fill("2.2229");
    await learner.getByLabel("Target FOB answer").fill("2.6152");
    await learner.getByRole("button", { name: "Check my sheet" }).click();
    await expect(learner.getByRole("status").filter({ hasText: "4 / 4" })).toBeVisible();
    await learner.getByLabel("Ease of practice").selectOption("4");
    await learner.getByLabel("Where did you get stuck?").selectOption("Units and conversions");
    await learner.getByLabel("One improvement (optional)").fill("Show the unit next to the formula.");
    await learner.getByRole("button", { name: "Send feedback" }).click();
    await expect(learner.getByText("Feedback saved.")).toBeVisible();
    await learner.getByLabel("Preferred pricing model").selectOption("Monthly");
    await learner.getByLabel("Feature you value most").selectOption("Repeat practice");
    await learner.getByLabel("Monthly · BDT per month").fill("300");
    await learner.getByRole("button", { name: "Send pricing survey" }).click();
    await expect(learner.getByText("Pricing survey saved.")).toBeVisible();
    await learner.reload();
    await expect(learner.getByText("Pricing survey saved.")).toBeVisible();
    expect(learnerPaths.every(path => path.startsWith("/api/lab/"))).toBe(true);

    await page.getByRole("button", { name: "Refresh results" }).click();
    await expect(page.getByText(/1 joined \/ 1 invited.*1 started/)).toBeVisible();
    await expect(page.getByText(/Guided case completion.*100.0%/)).toBeVisible();
    await expect(page.getByText("Show the unit next to the formula.")).toBeVisible();
    const amount = page.getByRole("row", { name: /Monthly · BDT per month/ });
    await expect(amount.getByRole("cell")).toHaveText(["300", "1"]);
    page.once("dialog", dialog => dialog.accept());
    await page.getByRole("button", { name: "Close cohort" }).click();
    await expect(page.getByText(/^Closed · Ends/)).toBeVisible();
    await learner.reload();
    await expect(learner.getByRole("button", { name: "Join closed pilot" })).toBeVisible();
  } finally {
    await visitor.close();
  }
});
