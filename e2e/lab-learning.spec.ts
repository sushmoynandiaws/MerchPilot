import { expect, test, type Page } from "@playwright/test";

test.use({ baseURL: "http://127.0.0.1:8138" });

const secret = "Learner-practice-pass-2027!";
const headers = { "X-MerchPilot": "1" };
const scope = "/api/lab/learning";

async function signIn(page: Page, handle: string, register = false) {
  await page.goto("/lab/?learn");
  if (register) await page.getByRole("button", { name: "Create a Lab account" }).click();
  await page.getByLabel("Lab username", { exact: true }).fill(handle);
  await page.getByLabel("Lab password", { exact: true }).fill(secret);
  await page.getByRole("button", { name: register ? "Create account" : "Sign in", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Learner workspace", exact: true })).toBeVisible();
}

test("Lab accounts sync across devices and mentor feedback stays private", async ({ page, browser, baseURL }) => {
  test.setTimeout(90000);
  const device = await browser.newContext({ baseURL, viewport: { width: 390, height: 844 } });
  const other = await browser.newContext({ baseURL });
  const platform = await browser.newContext({ baseURL });
  try {
    await signIn(page, "lab-student", true);
    expect((await page.request.get("/api/data")).status()).toBe(401);
    await page.getByRole("link", { name: "Open synced practice" }).click();
    await page.getByLabel("Body fabric answer (kg/pc)", { exact: true }).fill("0.252");
    await page.getByRole("button", { name: "Save and sync" }).click();
    await expect(page.getByText("Practice synced.", { exact: true })).toBeVisible();

    const mobile = await device.newPage();
    await signIn(mobile, "lab-student");
    await mobile.getByRole("link", { name: "Open synced practice" }).click();
    await expect(mobile.getByLabel("Body fabric answer (kg/pc)", { exact: true })).toHaveValue("0.252");
    for (const [label, answer] of [["Order body fabric answer", "302.40"], ["Total unit cost answer", "2.2229"], ["Target FOB answer", "2.6152"]]) {
      await mobile.getByLabel(label).fill(answer);
    }
    await mobile.getByRole("button", { name: "Check my sheet" }).click();
    await expect(mobile.getByRole("status").filter({ hasText: "4 / 4" })).toBeVisible();
    await mobile.getByRole("link", { name: "Learner workspace" }).click();
    await expect(mobile.getByText(/4\/4 correct/)).toBeVisible();

    await mobile.getByRole("button", { name: "Start assessment" }).click();
    await mobile.getByLabel("Weighted net body fabric").fill("0.2");
    await mobile.getByRole("button", { name: "Save assessment draft" }).click();
    await expect(mobile.getByText("Assessment draft synced.")).toBeVisible();
    const history = await (await mobile.request.get(scope + "/progress")).json();
    const id = history.assessments[0].id;
    await page.getByRole("link", { name: "Learner workspace" }).click();
    await page.getByRole("button", { name: "Resume assessment" }).click();
    await expect(page.getByLabel("Weighted net body fabric")).toHaveValue("0.2");
    await page.getByLabel("Gross body fabric").fill("0.2");
    await page.getByLabel("Order fabric requirement").fill("200");
    await page.getByLabel("Selected supplier").selectOption("A");
    await page.getByLabel("Unit cost with MOQ and setup").fill("2");
    await page.getByLabel("Target FOB").fill("2.5");
    await page.getByRole("button", { name: "Submit assessment" }).click();
    await expect(page.getByRole("status").filter({ hasText: /\/100.*Needs practice/ })).toBeVisible();
    await page.getByRole("button", { name: "Request mentor feedback" }).click();
    await expect(page.getByText("Mentor review requested.")).toBeVisible();
    expect(await mobile.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);

    const mentor = await other.newPage();
    await signIn(mentor, "lab-mentor", true);
    expect((await mentor.request.get(scope + "/assessment/" + id)).status()).toBe(404);
    expect((await mentor.request.get(scope + "/mentor")).status()).toBe(403);
    const managerPassword = "LabLearningManager-!234";
    for (const [path, data] of [
      ["/api/login", { role: "manager", password: "" }],
      ["/api/secure", { manager: managerPassword, assistant: "LabAssistant-!234", reviewer: "LabReviewer-!234" }],
      ["/api/login", { role: "manager", password: managerPassword }],
    ] as const) expect((await platform.request.post(path, { headers, data })).ok()).toBe(true);
    const admin = await platform.newPage();
    await admin.goto("/lab/?mentor-admin");
    await admin.getByLabel("Mentor Lab username").fill("lab-mentor");
    await admin.getByRole("button", { name: "Grant mentor access" }).click();
    await expect(admin.getByRole("button", { name: "Revoke access" })).toBeVisible();
    await mentor.reload();
    await mentor.getByRole("link", { name: "Mentor review queue" }).click();
    await mentor.locator("summary").filter({ hasText: "Assessment " + id }).click();
    await mentor.getByLabel("Mentor feedback").fill("Compare the suppliers after applying each MOQ.");
    await mentor.getByRole("button", { name: "Send mentor feedback" }).click();
    await expect(mentor.getByText("Mentor feedback sent.")).toBeVisible();
    await page.reload();
    await page.getByRole("button", { name: "Open assessment " + id }).click();
    await expect(page.getByText("Compare the suppliers after applying each MOQ.")).toBeVisible();

    await page.getByText("Delete Lab account and progress", { exact: true }).click();
    await page.getByLabel("Confirm Lab password").fill(secret);
    page.once("dialog", dialog => dialog.accept());
    await page.getByRole("button", { name: "Delete Lab account", exact: true }).click();
    await expect(page.getByRole("heading", { name: "Sign in to Lab" })).toBeVisible();
    expect((await mobile.request.get(scope + "/progress")).status()).toBe(401);
  } finally {
    await device.close();
    await other.close();
    await platform.close();
  }
});
