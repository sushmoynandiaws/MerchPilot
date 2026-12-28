import { expect, test } from "@playwright/test";

test("PO-7801 splits into two independently tracked factory allocations", async ({ page }) => {
  const session = await page.request.post("/api/login", {
    data: { role: "reviewer", password: "" },
    headers: { "X-MerchPilot": "1" },
  });
  expect(session.ok()).toBe(true);
  await page.goto("/#Orders/1/0/Verification");
  await page.getByRole("button", { name: "Factory split", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Factory split" })).toBeVisible();

  await page.getByLabel("Factory 2", { exact: true }).selectOption("Meghna Apparel");
  for (const [index, [qty, small, medium, large]] of [
    [700, 140, 420, 140],
    [500, 100, 300, 100],
  ].entries()) {
    const row = index + 1;
    await page.getByLabel("Pieces for allocation " + row).fill(String(qty));
    await page.getByLabel("S for allocation " + row, { exact: true }).fill(String(small));
    await page.getByLabel("M for allocation " + row, { exact: true }).fill(String(medium));
    await page.getByLabel("L for allocation " + row, { exact: true }).fill(String(large));
  }
  await page.getByLabel("Decision reason").fill("Allocate revised buyer quantity to two factories");
  await page.getByRole("button", { name: "Save factory split" }).click();
  const first = page.getByRole("row", { name: /Delta Knits.*700/ });
  const second = page.getByRole("row", { name: /Meghna Apparel.*500/ });
  await expect(first).toBeVisible();
  await expect(second).toBeVisible();
  await second.getByRole("link", { name: "Inspections" }).click();
  await expect(page).toHaveURL(/Quality%20Control\/1-1/);
  await expect(page.locator("select").filter({ has: page.locator('option[value="1-1"]') })).toHaveValue("1-1");

  await page.goto("/#Orders/1/0/Factory%20split");
  await second.getByRole("link", { name: "Consignments" }).click();
  await expect(page).toHaveURL(/Shipment%20Management\/1-1/);
  await expect(page.locator("select").filter({ has: page.locator('option[value="1-1"]') })).toHaveValue("1-1");

  const put = async (path: string, data: unknown) => {
    const result = await page.request.post("/api/" + path, {
      data, headers: { "X-MerchPilot": "1" },
    });
    expect(result.ok(), await result.text()).toBe(true);
    return result.json();
  };
  const readOrder = async () => {
    const current = await (await page.request.get("/api/data")).json();
    return { order: current.orders.find((order: { id: number }) => order.id === 1), today: current.today };
  };
  const { order, today } = await readOrder();
  await put("orders/1", { action: "document", line: 0, version: order.version,
    kind: "Supplier", values: { qty: 700, delivery: order.lines[0].buyer.delivery },
    text: "Factory confirms 700 pieces" });
  const confirmed = (await readOrder()).order;
  await put("orders/1", { action: "approve", line: 0, version: confirmed.version,
    fields: confirmed.lines[0].eligible, reason: "Factory terms confirmed" });
  const scope = { order: 1, line: 0 };
  const records = await put("merch/read", scope);
  await put("merch/save", { ...scope, version: records.version, revision: records.rows.length,
    data: { kind: "Booking", consignment: "PO-7801-A", quantity: 700, mode: "Sea",
      forwarder: "QA forwarder", vessel_flight: "QA vessel", booking: "QA booking", etd: today, eta: today } });

  await page.goto("/#Shipment%20Management/1-0");
  await page.reload();
  await page.getByRole("button", { name: "Export documents", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Export documents", exact: true })).toBeVisible();
  for (const [label, value] of [
    ["Invoice number", "INV-7801-A"],
    ["Exporter name", "QA Exporter"],
    ["Exporter address", "Dhaka"],
    ["Buyer address", "London"],
    ["Goods description", "Cotton polo"],
    ["Destination", "United Kingdom"],
    ["Trade term and place", "FOB Chattogram"],
    ["Sales contract reference", "SC-7801"],
    ["Last carton, row 1", "14"],
    ["S per carton, row 1", "10"],
    ["M per carton, row 1", "30"],
    ["L per carton, row 1", "10"],
    ["Net kg, row 1", "10"],
    ["Gross kg, row 1", "11"],
  ]) {
    await page.getByLabel(label, { exact: true }).fill(value);
  }
  await page.getByRole("button", { name: "Save export documents" }).click();
  await expect(page.getByText("USD 3395.00", { exact: true })).toBeVisible();
  await expect(page.getByText("14 cartons · 140 kg net · 154 kg gross", { exact: true })).toBeVisible();

  for (const [label, extension] of [
    ["Packing list PDF", ".pdf"], ["Commercial invoice PDF", ".pdf"], ["UD worksheet XLSX", ".xlsx"],
  ]) {
    const [download] = await Promise.all([
      page.waitForEvent("download"), page.getByRole("button", { name: label, exact: true }).click(),
    ]);
    expect(download.suggestedFilename()).toMatch(new RegExp(extension + "$"));
    expect(await download.failure()).toBeNull();
  }
  await page.getByLabel("Application reference").fill("UD-7801-APPLICATION");
  await page.getByLabel("Portal receipt or evidence reference").fill("Acknowledgement A");
  await page.getByRole("button", { name: "Save UD reference" }).click();
  await expect(page.getByText("BGMEA · Submitted", { exact: true })).toBeVisible();

  await page.goto("/#T&A%20calendar/1/0");
  await page.reload();
  const button = (name: string) => page.getByRole("button", { name, exact: true });
  await button("Buyer T&A templates").click();
  await page.getByLabel("Template buyer", { exact: true }).selectOption(order.buyer);
  await page.getByLabel("Template name").fill("Standard Polo");
  await page.getByLabel("Inspection", { exact: true }).fill("2");
  await button("Save buyer template").click();
  await expect(page.getByRole("option", { name: /Standard Polo/ })).toHaveCount(1);
  await page.keyboard.press("Escape");
  const edit = page.getByRole("row").filter({ hasText: "Shipment" }).getByRole("button", { name: "Edit plan" });
  await edit.click();
  await button("Use buyer template").click();
  await page.getByLabel("T&A template", { exact: true }).selectOption({ label: "Standard Polo" });
  await button("Apply template").click();
  await expect(page.getByRole("dialog")).toHaveCount(0);
  const applied = (await readOrder()).order;
  expect(applied.lines.map((line: { plan: { template: { name: string } } }) =>
    line.plan.template.name)).toEqual(["Standard Polo", "Standard Polo"]);
});
