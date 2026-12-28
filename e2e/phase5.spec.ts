import { expect, test } from "@playwright/test";

test("manager can inspect automation and AI health on desktop and phone", async ({
  page,
}) => {
  const errors: string[] = [];
  page.on("pageerror", (error) => errors.push(error.message));
  await page.goto("/#Security");
  const button = (name: string) =>
    page.getByRole("button", { name, exact: true });
  await button("Account and roles").click();
  await page.getByRole("button", { name: /Maya Karim/ }).click();
  await expect(button("Account and roles")).toContainText("Maya Karim");
  await button("Operations").click();
  await expect(
    page.getByRole("heading", { name: "System health" }),
  ).toBeVisible();
  await expect(page.getByText("Database · Connected")).toBeVisible();
  await expect(
    page.getByRole("heading", { name: /Sign-in review/ }),
  ).toBeVisible();
  await button("Refresh health").click();
  await expect(page.getByText("Database · Connected")).toBeVisible();
  await page.screenshot({ path: "test-results/phase5-health.png" });
  await page
    .getByRole("region", { name: "System health" })
    .getByRole("button", { name: "AI request monitoring" })
    .click();
  const monitor = page.getByRole("region", { name: "AI request monitoring" });
  await expect(monitor).toBeVisible();
  await page.setViewportSize({ width: 390, height: 844 });
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(390);
  await monitor.screenshot({ path: "test-results/phase5-monitor-phone.png" });
  expect(errors).toEqual([]);
});
