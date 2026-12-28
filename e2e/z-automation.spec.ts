import { test, expect } from "@playwright/test";

test("mailbox to human review and AI sandbox", async ({ page }) => {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  const button = (name: string) =>
    page.getByRole("button", { name, exact: true });
  await page.setViewportSize({ width: 1440, height: 1050 });
  await page.goto("/");
  await button("Mailbox").click();
  await button("Load sample mail").click();
  await expect(
    page.getByRole("heading", { name: /Revised quantity confirmed/ }),
  ).toBeVisible();
  await expect(page.getByText("3 new messages")).toBeHidden();
  await expect(
    page.locator("nav").getByText("3", { exact: true }),
  ).toBeVisible();
  await page.screenshot({ path: "test-results/mailbox.png" });
  await button("Load sample mail").click();
  await expect(page.locator(".letter")).toHaveCount(3);
  const search = page.getByRole("searchbox", { name: "Search mailbox" });
  await search.fill("Fabric specification");
  await expect(page.locator(".letter")).toHaveCount(1);
  await expect(page.locator(".letter").first()).toContainText(
    "Fabric specification",
  );
  await search.fill("");
  await expect(page.locator(".letter")).toHaveCount(3);
  await page.getByRole("button", { name: /Fabric specification/ }).click();
  await button("Review & link").click();
  const modal = page.getByRole("dialog");
  await expect(modal.locator('input[name="gsm"]')).toHaveValue("201");
  await expect(
    modal.getByRole("combobox", { name: "Source", exact: true }),
  ).toHaveValue("Buyer");
  await button("Save evidence").click();
  await expect(modal).toHaveCount(0);
  await page
    .locator("button")
    .filter({ hasText: /Linked\s*1/ })
    .first()
    .click();
  await expect(page.getByText(/Linked by Noor/)).toBeVisible();
  await page.route("**/api/work", async (route) => {
    const response = await route.fetch();
    await route.fulfill({
      response,
      json: { ...(await response.json()), cloud: true },
    });
  });
  await button("Analyse message").click();
  const mode = page.getByLabel("Analysis mode");
  await expect(mode).toHaveValue("local");
  await expect(page.getByText("Source review")).toBeVisible();
  await mode.selectOption("cloud");
  await expect(page.getByText("Source review")).toBeHidden();
  const sent = page.waitForRequest("**/api/assistant");
  await button("Analyse message").click();
  expect((await sent).postDataJSON()).toMatchObject({
    mail_id: 1,
    mode: "cloud",
  });
  await expect(page.getByText(/Cloud analysis is disabled/)).toBeVisible();
  await page.unroute("**/api/work");
  await button("AI gateway").click();
  await button("Run test").click();
  await expect(page.getByText("Quantity · 1200")).toBeVisible();
  await expect(page.getByText("Order updated")).toBeHidden();
  await page.evaluate(() => window.scrollTo(0, 0));
  await page.screenshot({ path: "test-results/gateway.png" });
  await page.setViewportSize({ width: 390, height: 840 });
  await expect(page.getByText("Provider routing")).toBeVisible();
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(390);
  await button("Open menu").click();
  await button("Mailbox").click();
  await expect(
    page.getByRole("heading", { name: /Revised quantity confirmed/ }),
  ).toBeVisible();
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(390);
  expect(errors).toEqual([]);
});

test("manager protects the test workspace, signs back in and opens both connection forms", async ({
  page,
}) => {
  test.setTimeout(90000);
  const ready = expect.configure({ timeout: 20000 });
  const button = (name: string) =>
    page.getByRole("button", { name, exact: true });
  await page.goto("/#Mailbox");
  await ready(button("Connect mailbox")).toBeDisabled();
  await button("Account and roles").click();
  await page.getByRole("button", { name: /Maya Karim/ }).click();
  await button("Set passwords").click();
  for (const role of ["assistant", "manager", "reviewer", "repeat"]) {
    await page
      .locator('input[name="' + role + '"]')
      .fill("test-only-password-" + (role === "repeat" ? "manager" : role));
  }
  await button("Protect and sign out").click();
  await ready(page.getByPlaceholder("Password")).toBeVisible();
  await page.goto("/about/");
  await page.locator("header .login").click();
  await expect(page.getByLabel("Employee login")).toBeVisible();
  await expect(button("Demo as Manager")).toHaveCount(0);
  await expect(button("Sign in as Reporting assistant")).toBeVisible();
  await expect(button("Sign in as Merchandiser")).toBeVisible();
  await expect(page.getByRole("link", { name: "Buyer or factory sign-in" })).toHaveAttribute("href", "?portal=1");
  await page.getByPlaceholder("Password").fill("test-only-password-manager");
  await button("Sign in as Manager").click();
  await ready(
    page.getByRole("heading", { name: "Order overview" }),
  ).toBeVisible();
  await button("Mailbox").click();
  await button("Connect mailbox").click();
  await expect(page.locator('input[name="folder"]')).toHaveValue("MerchPilot");
  await expect(button("Verify and connect")).toBeEnabled();
  await page.getByRole("dialog").getByRole("combobox").selectOption("Google");
  await expect(button("Continue to Google")).toBeDisabled();
  await button("Close").click();
  await button("AI gateway").click();
  await button("Add provider").click();
  await expect(button("Verify and save")).toBeVisible();
  await expect(page.getByRole("dialog")).toContainText("Gemini");
  await button("Close").click();
  await button("Security").click();
  await expect(
    page.getByRole("heading", { name: "Active sessions" }),
  ).toBeVisible();
  await button("Employees").click();
  await button("New employee").click();
  await page.locator('dialog input[name="login"]').fill("floor-test");
  await page.locator('dialog input[name="name"]').fill("Test Operator");
  await page
    .locator('dialog select[name="department"]')
    .selectOption("Production");
  await page
    .locator('dialog input[name="password"]')
    .fill("production-test-only");
  await page.locator('dialog input[value="Northline"]').check();
  await button("Save employee").click();
  await ready(page.getByText("floor-test")).toBeVisible();
  await button("Account and roles").click();
  await button("Sign out").click();
  await expect(button("Sign in as Reporting assistant")).toHaveCount(0);
  await expect(button("Sign in as Merchandiser")).toHaveCount(0);
  await page.getByLabel("Employee login").fill("floor-test");
  await page.getByPlaceholder("Password").fill("production-test-only");
  await button("Sign in").click();
  await expect(
    page.getByText("Production access", { exact: false }),
  ).toBeVisible();
  await expect(button("Mailbox")).toHaveCount(0);
  await button("Production").click();
  await expect(page.getByText("GC-001").first()).toBeVisible();
  await expect(page.getByText("GC-002")).toHaveCount(0);
  await page.getByText("GC-001").first().click();
  await expect(page.getByText("Production progress")).toBeVisible();
});
