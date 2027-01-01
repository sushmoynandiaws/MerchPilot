import { test, expect } from "@playwright/test";
import { randomBytes } from "node:crypto";
import { readFile } from "node:fs/promises";
import { coach, numericQuestion, questions, type Numerical, type Turn } from "../src/career-interview";
import { roles } from "../src/career-roles";

test("Career bank has distinct prompts and each role has a responsive five-turn interview", async ({
  request,
}) => {
  const data: Numerical[] = await (await request.get("/api/lab/career/numbers")).json();
  const all = [...questions, ...data.map(numericQuestion)];
  expect(all).toHaveLength(1068);
  expect(new Set(all.map((q) => q.id)).size).toBe(all.length);
  expect(new Set(all.map((q) => q.prompt.toLowerCase())).size).toBe(all.length);
  expect(
    all.every(
      (q) =>
        roles.includes(q.role) &&
        q.answer.length > 9 &&
        !q.prompt.includes("undefined") &&
        !q.answer.includes("undefined"),
    ),
  ).toBeTruthy();
  for (const role of roles) {
    let q = questions.find((item) => item.role === role)!;
    expect(coach(q, q.answer, []).turn.match).toBe(100);
    expect(coach(q, "no relevant terms here", []).next.topic).toBe("Evidence");
    const history: Turn[] = [];
    for (let i = 0; i < 5; i++) {
      expect(q.role).toBe(role);
      const { turn, next } = coach(q, "Compare order and factory records with the original approval", history);
      history.push(turn);
      q = next;
    }
    expect(new Set(history.map((t) => t.q.id)).size).toBe(5);
  }
});

test("Career CV, export, import, local bookmarks and mock do not expose a draft to ERP", async ({ page }) => {
  test.setTimeout(75000);
  page.on("dialog", (dialog) => dialog.accept());
  const calls: string[] = [];
  page.on("request", (req) => {
    const p = new URL(req.url()).pathname;
    if (p.startsWith("/api/")) calls.push(p);
  });
  await page.goto("/lab/");
  await page.getByRole("link", { name: "Career Lab" }).click();
  const button = (name: string) => page.getByRole("button", { name, exact: true });
  const tab = (name: string) => page.getByRole("link", { name, exact: true });
  calls.length = 0;
  await page.getByLabel("Target role").selectOption("ERP Reporting Assistant");
  await button("Use example").click();
  await page.getByLabel("Full name").fill("Alex Sample");
  await button("Save draft").click();
  await page.reload();
  await expect(page.getByLabel("Full name")).toHaveValue("");
  await button("Restore").click();
  await expect(page.getByLabel("Full name")).toHaveValue("Alex Sample");
  expect(calls).toEqual([]);
  for (const type of ["PDF", "Word"]) {
    const event = page.waitForEvent("download");
    await button(type).click();
    const download = await event;
    const bytes = await readFile(await download.path());
    expect(bytes.subarray(0, 2).toString()).toBe(type === "PDF" ? "%P" : "PK");
    await page
      .getByLabel("Import CV")
      .setInputFiles({ name: download.suggestedFilename(), mimeType: "application/octet-stream", buffer: bytes });
    await expect(page.getByLabel("Extracted CV")).toHaveValue(/Alex Sample/);
    await button("Fill recognised fields").click();
    await expect(page.getByLabel("Location", { exact: true })).toHaveValue("Dhaka, Bangladesh");
    await expect(page.getByLabel("Phone", { exact: true })).toHaveValue("");
    await button("Dismiss text").click();
  }
  await tab("Question bank").click();
  await expect(page.getByText("1,068 of 1,068 questions")).toBeVisible();
  await page.getByLabel("Role filter").selectOption("ERP Reporting Assistant");
  await page.getByLabel("Search questions").fill("duplicate order rows");
  await expect(page.locator(".question-list article")).toHaveCount(3);
  await page.locator(".question-list .save").first().click();
  await button("Saved (1)").click();
  await expect(page.locator(".question-list article")).toHaveCount(1);
  await page.locator(".question-list summary").first().click();
  await button("Practise in mock interview").click();
  const before = calls.slice();
  for (let i = 0; i < 5; i++) {
    await page
      .getByLabel("Your answer")
      .fill("I will compare PO lines with the revision and check the duplicate row.");
    await button("Review answer").click();
    await expect(page.getByText(/Coach feedback/)).toBeVisible();
    await button(i === 4 ? "See interview review" : "Next question").click();
  }
  await expect(page.getByText("Interview review", { exact: true })).toBeVisible();
  expect(calls).toEqual(before);
  await tab("CV builder").click();
  await expect(page.locator(".resume")).toContainText("Alex Sample");
  await button("Clear CV").click();
  await expect(page.getByLabel("Full name")).toHaveValue("");
  expect(calls.every((p) => p.startsWith("/api/lab/career/"))).toBe(true);
});

test("Career practical test, learner report, anonymous link and revocation", async ({ page, browser }) => {
  test.setTimeout(75000);
  const handle = "candidate-" + randomBytes(5).toString("hex");
  const password = randomBytes(20).toString("hex");
  const button = (name: string) => page.getByRole("button", { name, exact: true });
  page.on("dialog", (d) => d.accept());
  const guest = await browser.newPage({ viewport: { width: 360, height: 800 } });
  let registered = false;
  try {
    await page.goto("/lab/career/#practical");
    const response = page.waitForResponse((r) => r.url().endsWith("/career/assessment"));
    await button("Start practical test").click();
    const data = await (await response).json();
    expect(data.tasks[0].expected).toBeUndefined();
    const totals = data.rows.reduce((n: number, r: [string, number, number]) => n + r[2], 0);
    const held = Number(data.brief[2].match(/(\d+) packed/)[1]);
    const carton = Number(data.brief[2].match(/hold (\d+) pieces/)[1]);
    const rate = Number(data.brief[1].match(/USD ([\d.]+)/)[1]);
    const good = totals - held;
    const answers = [
      "=SUM(B2:B5)",
      "=SUM(C2:C5)",
      "=B6-C6",
      "Flag the mismatch",
      "Navy only",
      "Conditional production target",
      String(good),
      String(Math.floor(good / carton)),
      (good * rate).toFixed(2),
      "Isolate the hold and request clearance",
    ];
    await page.setViewportSize({ width: 320, height: 780 });
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBeTruthy();
    for (const [i, s] of answers.entries()) {
      const field = page.getByLabel("Answer " + (i + 1), { exact: true });
      if (data.tasks[i].options.length) await field.selectOption(s);
      else await field.fill(s);
    }
    await button("Submit for scoring").click();
    await expect(page.getByText("100/100 · Passed")).toBeVisible();
    await button("Sign in to Lab").click();
    await button("Create a Lab account").click();
    await page.getByLabel("Lab username").fill(handle);
    await page.getByLabel("Lab password").fill(password);
    await button("Create account").click();
    await expect(button("Create report link")).toBeVisible();
    registered = true;
    await button("Create report link").click();
    await expect(page.getByLabel("Skill report URL")).toHaveValue(/#report=/);
    const link = await page.getByLabel("Skill report URL").inputValue();
    await guest.goto(link);
    await expect(guest.locator(".report")).toContainText("100/100");
    await expect(guest.locator("body")).not.toContainText(handle);
    await button("Revoke link").click();
    await expect(page.getByText(/No active link/)).toBeVisible();
    await guest.reload();
    await expect(guest.getByRole("alert")).toContainText("revoked");
  } finally {
    await guest.close();
    if (registered)
      expect(
        (
          await page.request.post("/api/lab/learning/delete-account", {
            headers: { "X-MerchPilot": "1" },
            data: { password },
          })
        ).ok(),
      ).toBeTruthy();
  }
});
