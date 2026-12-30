import { expect, test, type Page } from "@playwright/test";

test.use({ baseURL: "http://127.0.0.1:8139" });
const headers = { "X-MerchPilot": "1" };
const learner = "/api/lab/learning";
const password = "ExpandedTraining-!2027";

async function createLearner(page: Page, handle: string) {
  expect((await page.request.post(learner + "/account/register", { headers, data: { handle, password } })).ok()).toBe(true);
}

test("Lab expanded costing, simulations and institute cohort evidence", async ({ page, browser, baseURL }) => {
  test.setTimeout(100000);
  const managerContext = await browser.newContext({ baseURL });
  const coordinatorContext = await browser.newContext({ baseURL });
  const learnerContext = await browser.newContext({ baseURL, viewport: { width: 390, height: 844 } });
  try {
    await page.goto("/lab/?tracks");
    for (const [style, rows] of [
      ["Woven Shirt", [["Marker length per piece", "1.3625"], ["Purchased fabric", "1684.04"], ["Order unit cost", "5.9408"], ["Target FOB", "6.9891"]]],
      ["Denim", [["Pieces to cut", "1250"], ["Purchased denim", "1864.52"], ["Washing cost per delivered piece", "0.5250"], ["Order unit cost", "10.1458"], ["Target FOB", "11.9363"]]],
      ["Sweater", [["Gross yarn requirement", "397.83"], ["Cones to purchase", "336"], ["Purchased yarn", "420.00"], ["Order unit cost", "4.5450"], ["Target FOB", "5.3471"]]],
    ] as const) {
      await page.getByRole("button", { name: style, exact: true }).click();
      for (const [label, value] of rows) await page.getByLabel(label, { exact: true }).fill(value);
      await page.getByRole("button", { name: "Check costing" }).click();
      await expect(page.getByRole("status").filter({ hasText: rows.length + " / " + rows.length + " correct" })).toBeVisible();
    }
    const [file] = await Promise.all([page.waitForEvent("download"), page.getByRole("button", { name: "Export Excel" }).click()]);
    expect(file.suggestedFilename()).toBe("MerchPilot-Lab-Sweater-Costing.xlsx");
    await page.getByRole("button", { name: "Retry with new numbers" }).click();
    await expect(page.getByText("Practice set 2 / 10")).toBeVisible();
    await page.reload();
    await expect(page.getByText("Practice set 2 / 10")).toBeVisible();
    await expect(page.getByLabel("Cones to purchase")).toHaveValue("");

    const coordinator = await coordinatorContext.newPage();
    await createLearner(coordinator, "institute-coordinator");
    const manager = await managerContext.newPage();
    for (const [path, data] of [
      ["/api/login", { role: "manager", password: "" }],
      ["/api/secure", { manager: password, assistant: "InstituteAssist-!123", reviewer: "InstituteReview-!123" }],
      ["/api/login", { role: "manager", password }],
    ] as const) expect((await manager.request.post(path, { headers, data })).ok()).toBe(true);
    await manager.goto("/lab/?institute-admin");
    await manager.getByLabel("Institute name", { exact: true }).fill("Training Institute A");
    await manager.getByLabel("Cohort name", { exact: true }).fill("Woven Merchandising Class");
    await manager.getByLabel("Coordinator Lab username").fill("institute-coordinator");
    await manager.getByRole("button", { name: "Create institute cohort" }).click();
    await expect(manager.getByText("0 joined / 0 invited", { exact: false })).toBeVisible();
    await coordinator.goto("/lab/?institutes");
    await coordinator.getByRole("button", { name: "Generate institute invites" }).click();
    const invite = await coordinator.getByLabel("New institute invite codes", { exact: false }).inputValue();
    expect(invite.length).toBe(24);

    const student = await learnerContext.newPage();
    await createLearner(student, "institute-learner");
    expect((await student.request.get("/api/data")).status()).toBe(401);
    await student.goto("/lab/?institutes");
    await student.getByLabel("Institute invite code").fill(invite);
    await student.getByRole("checkbox", { name: /aggregate completion report/ }).check();
    await student.getByRole("button", { name: "Join institute cohort" }).click();
    await expect(student.getByRole("heading", { name: "Your cohorts" })).toBeVisible();
    await student.getByRole("link", { name: "Open cohort training" }).click();
    await student.getByRole("button", { name: "QA inspection" }).click();
    await student.getByLabel("Which class exceeds its acceptance limit?").selectOption("Major");
    await student.getByLabel("What happens to the affected lot?").selectOption("Hold for rework and reinspection");
    await student.getByLabel("What evidence should the reviewer record?").selectOption("Affected lot, defects, owner and reinspection result");
    await student.getByRole("button", { name: "Check decisions" }).click();
    await expect(student.getByText("3 / 3 correct", { exact: true })).toBeVisible();
    expect(await student.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);

    await student.getByRole("button", { name: "T&A planning" }).click();
    await expect(student.getByLabel("Earliest feasible handover if inspection passes")).toBeVisible();
    await student.getByRole("button", { name: "Shipping release" }).click();
    await expect(student.getByLabel("What can ship now?")).toBeVisible();
    await coordinator.getByRole("button", { name: "Refresh cohort results" }).click();
    await expect(coordinator.getByRole("row", { name: /QA inspection/ })).toContainText("1 / 1");
    await expect(coordinator.getByRole("row", { name: /Shipping release/ })).toContainText("0 / 1");
    const access = await (await coordinator.request.get(learner + "/institute")).json();
    expect((await student.request.get(learner + "/institute/" + access.managed[0].id + "/report")).status()).toBe(404);
  } finally {
    await managerContext.close();
    await coordinatorContext.close();
    await learnerContext.close();
  }
});
