import { test, expect } from "@playwright/test";

test("filter drill-down, dependent tasks and manager view", async ({
  page,
}) => {
  await page.goto("/");
  await page.getByRole("button", { name: /Awaiting review/ }).click();
  await expect(
    page.getByRole("button", { name: "Approval", exact: true }),
  ).toHaveClass("on");
  await expect(page.getByText("Size total mismatch")).toHaveCount(0);
  await page.getByRole("button", { name: "Overview" }).click();
  await page.getByRole("button", { name: "Filters" }).click();
  await page.getByLabel("Filter by buyer").selectOption("Field & Form");
  await expect(page.getByText("GC-001", { exact: true })).toHaveCount(0);
  await page.getByRole("button", { name: "GC-003", exact: true }).click();
  await page.getByRole("button", { name: "Tasks", exact: true }).click();
  for (const [i, label] of [
    "Ask about missing sizes",
    "Check revised sizes",
  ].entries()) {
    await page.getByRole("button", { name: "New task" }).click();
    await page.getByLabel("Next action").fill(label);
    if (i) await page.getByLabel("Depends on").selectOption("1");
    await page.getByRole("button", { name: "Save", exact: true }).click();
    await expect(page.getByRole("dialog")).toHaveCount(0);
  }
  await expect(page.getByText("Blocked", { exact: true })).toBeDisabled();
  await page.getByRole("button", { name: "Complete", exact: true }).click();
  await page.getByLabel("Reason / details").fill("Answer received");
  await page.getByRole("button", { name: "Save", exact: true }).click();
  await expect(page.getByText("Blocked", { exact: true })).toHaveCount(0);
  await page.getByRole("button", { name: "Account and roles" }).click();
  await page.getByRole("button", { name: /Maya Karim/ }).click();
  await expect(page.getByRole("button", { name: "New task" })).toHaveCount(0);
});
