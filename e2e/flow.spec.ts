import { test, expect } from "@playwright/test";

const evidenceTest = test.extend({ baseURL: "http://127.0.0.1:8134" });
const mailboxTest = test.extend({ baseURL: "http://127.0.0.1:8135" });

evidenceTest("assistant to reviewer, archived evidence, decision and report", async ({
  page,
}) => {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  const click = (name: string) =>
    page.getByRole("button", { name, exact: true }).click();
  await page.setViewportSize({ width: 1440, height: 1000 });
  await page.goto("/");
  await expect(page).toHaveTitle(
    "MerchPilot · Your AI-Powered Merchandising Partner.",
  );
  await expect(page.locator("aside .brand")).toContainText("MerchPilot");
  await expect(page.locator("aside .brand small")).toHaveText(
    "Your AI-Powered Merchandising Partner.",
  );
  await expect(
    page.getByRole("button", { name: "GC-001", exact: true }),
  ).toBeVisible();
  await page.evaluate(() => document.fonts.ready);
  await page.screenshot({ path: "test-results/preview.png" });
  await click("GC-001");
  await expect(page.getByText(/200 pcs short/).first()).toBeVisible();
  await page.screenshot({ path: "test-results/verification.png" });
  await click("Add evidence");
  await page
    .getByPlaceholder("Paste a source email or load a text PDF")
    .fill("We confirm 1,200 pieces.");
  await click("Suggest fields");
  await expect(page.getByText(/suggestions. Verify/)).toBeVisible();
  await click("Save evidence");
  await expect(page.getByText("Archive missing")).toBeVisible();
  await click("See source");
  await click("Overview");
  await page.getByRole("button", { name: /To archive/ }).click();
  await expect(page.getByLabel("Document status")).toHaveValue("Unarchived");
  await page.getByLabel("Search evidence").fill("1,200 pieces");
  await page.locator("button.issue").filter({ hasText: "GC-001" }).click();
  await click("Archive source");
  await expect(
    page.getByRole("button", { name: "Archive source" }),
  ).toHaveCount(0);
  await click("Verification");
  await expect(page.getByText("Review fields")).toHaveCount(0);
  await click("Account and roles");
  await page.getByRole("button", { name: /Arif Hasan/ }).click();
  await click("Review fields");
  await page
    .getByLabel("Reason / details")
    .fill("Corrected confirmation received");
  await click("Approve selected");
  await expect(page.getByText("All sources reconciled.")).toBeVisible();
  await click("History");
  await expect(page.getByText(/Corrected confirmation received/)).toBeVisible();
  await click("Reports");
  await expect(page.getByText(/GC-003 \/ PO/)).toBeVisible();
  for (let f of ["PDF", "XLSX"]) {
    const [file] = await Promise.all([page.waitForEvent("download"), click(f)]);
    expect(await file.failure()).toBeNull();
  }
  await click("Overview");
  await click("GC-002");
  await page.locator(".tabs").getByText("Production").click();
  await expect(page.getByText("40%", { exact: true })).toBeVisible();
  await click("Inspect");
  await expect(page.getByLabel("Reference", { exact: true })).toHaveValue(
    "2-0",
  );
  expect(errors).toEqual([]);
});
test("phone layout and new PO", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/");
  await expect(page.getByText("Order overview")).toBeVisible();
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(390);
  await page.screenshot({ path: "test-results/mobile.png", fullPage: true });
  await page.getByRole("button", { name: "New order" }).click();
  const form = page.getByRole("dialog");
  await form.getByLabel("PO reference").fill("PO-PHONE");
  for (let k of ["buyer", "factory"])
    await form.locator("select[name=" + k + "]").selectOption({ index: 1 });
  for (let [k, v] of Object.entries({
    color: "Navy",
    qty: "500",
    style: "Shirt",
    price: "4.60",
    delivery: "2028-01-12",
    pack: "0",
    sizes: "S:200, M:300",
  })) {
    await form.locator('input[name="0-' + k + '"]').fill(v);
  }
  await form.getByText("Create order").click();
  await expect(page.getByText("Source comparison")).toBeVisible();
  await expect(page.getByText("Quantity pending")).toBeVisible();
});
mailboxTest("lock guide, mistake-proof reference, and record evidence shortcuts", async ({
  page,
}) => {
  // The sample email repeats an already-approved quantity in this scenario.
  const post = async (path: string, data: Record<string, unknown>) => {
    const response = await page.request.post("/api/" + path, {
      data,
      headers: { "X-MerchPilot": "1" },
    });
    expect(response.ok(), await response.text()).toBe(true);
  };
  await post("login", { role: "reviewer", password: "" });
  const state = await (await page.request.get("/api/data")).json();
  const po = state.orders.find((order: { ref: string }) => order.ref === "PO-7801");
  const path = "orders/" + po.id;
  await post(path, {
    action: "document", version: po.version, kind: "Supplier",
    values: { qty: 1200 }, text: "Supplier confirmed the revised 1,200 pieces.",
  });
  await post(path, {
    action: "archive", version: po.version + 1, doc: po.lines[0].docs.length + 1,
  });
  await post(path, {
    action: "approve", version: po.version + 2, fields: ["qty", "sizes"],
    reason: "Buyer revision and supplier confirmation agree",
  });
  await post("login", { role: "assistant", password: "" });

  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  await page.setViewportSize({ width: 1280, height: 900 });
  await page.goto("/");
  await page.getByRole("button", { name: "New order" }).click();
  const form = page.getByRole("dialog");
  await form.getByLabel("PO reference").fill("PO-UX-1");
  for (let k of ["buyer", "factory"])
    await form.locator("select[name=" + k + "]").selectOption({ index: 1 });
  for (let [k, v] of Object.entries({
    color: "Navy",
    qty: "1000",
    style: "Tee",
    price: "4.65",
    delivery: "2028-03-03",
  })) {
    await form.locator('input[name="0-' + k + '"]').fill(v);
  }
  await form.getByText("Create order").click();
  await expect(page.getByText("Quantity locked:")).toBeVisible();

  // Open issues: Record evidence pre-selects Supplier for Quantity pending and Buyer for Size breakdown missing
  const qtyIssue = page.locator(".issue").filter({ hasText: "Quantity pending" });
  await qtyIssue.getByRole("button", { name: "Record evidence" }).click();
  await expect(
    form.getByRole("combobox", { name: "Source", exact: true }),
  ).toHaveValue("Supplier");
  await expect(form.locator('input[name="ref"]')).toHaveCount(0);
  await form.getByRole("button", { name: "Close" }).click();

  // Production tab: Why Locked? checklist + one-click Buyer size breakdown shortcut + mistake-proof ref warning
  await page.locator(".tabs").getByText("Production").click();
  await expect(page.getByText("Who approves: Merchandiser")).toBeVisible();
  await page.getByRole("button", { name: "Add Buyer size breakdown" }).click();
  await expect(
    form.getByRole("combobox", { name: "Source", exact: true }),
  ).toHaveValue("Buyer");
  await form.getByLabel(/Change PO reference/).check();
  await form.locator('input[name="ref"]').fill("WRONG-PO");
  await expect(form.getByText(/Does not match original PO \(PO-UX-1\)/)).toBeVisible();
  await form
    .getByPlaceholder("Paste a source email or load a text PDF")
    .fill("Wrong ref test");
  await form.getByRole("button", { name: "Save evidence" }).click();

  // Verification tab: clear banner explains why approval is blocked + WhatsApp link present
  await page.getByRole("button", { name: "Go to Verification" }).click();
  await expect(
    page.getByText(/Approval blocked for all fields: Reference mismatch/),
  ).toBeVisible();
  await expect(
    page.locator(".issue a.btn", { hasText: "WhatsApp" }).first(),
  ).toHaveAttribute("href", /^https:\/\/wa\.me\/.*\?text=/);

  // Mailbox Side-by-Side Diff + Follow-ups WhatsApp link
  await page.locator("nav").getByRole("button", { name: "Mailbox", exact: true }).click();
  await page.getByRole("button", { name: "Load sample mail" }).click();
  await page.getByRole("button", { name: "Review & link" }).click();
  const dlg = page.getByRole("dialog");
  await expect(dlg.getByText(/Side-by-side diff/)).toBeVisible();
  const qtyRow = dlg.getByRole("row").filter({ hasText: "Quantity" });
  const refRow = dlg.getByRole("row").filter({ hasText: "Reference" });
  await expect(qtyRow.getByText("Matches ERP")).toBeVisible();
  await expect(refRow.getByText("Matches ERP")).toBeVisible();
  await expect(dlg.getByLabel(/Change PO reference/)).not.toBeChecked();
  const orderSel = dlg.getByRole("combobox", { name: "Order", exact: true });
  const updated = await (await page.request.get("/api/data")).json();
  const other = updated.orders.find((order: { ref: string }) => order.ref === "PO-UX-1");
  await orderSel.selectOption(String(other.id));
  await dlg
    .getByRole("combobox", { name: "Order line", exact: true })
    .selectOption({ index: 1 });
  await expect(qtyRow.getByText("Changed / new")).toBeVisible();
  await expect(refRow.getByText("Changed / new")).toBeVisible();
  await expect(dlg.getByLabel(/Change PO reference/)).toBeChecked();
  await dlg.getByRole("button", { name: "Close" }).click();

  await page.locator("nav").getByRole("button", { name: "Follow-ups", exact: true }).click();
  await expect(
    page.locator("table a.btn", { hasText: "WhatsApp" }).first(),
  ).toHaveAttribute("href", /^https:\/\/wa\.me\/.*\?text=/);
  await page.getByRole("button", { name: "Draft", exact: true }).first().click();
  await expect(
    page.getByRole("dialog").getByRole("link", { name: "Open in WhatsApp" }),
  ).toHaveAttribute("href", /^https:\/\/wa\.me\/.*\?text=/);
  expect(errors).toEqual([]);
});
