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
    await page.getByLabel("Pieces for allocation " + row, { exact: true }).fill(String(qty));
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
  let sampling = (await readOrder()).order;
  while (sampling.lines[0].sample !== "Approved") {
    await put("orders/1", {
      action: "sample", line: 0, stage: sampling.lines[0].nextStages[0],
      reason: "QA sample check", version: sampling.version,
    });
    sampling = (await readOrder()).order;
  }
  for (const stage of ["Cutting", "Sewing", "Finishing", "Packing"]) {
    await put("orders/1", { action: "production", line: 0, stage, count: 700, version: (await readOrder()).order.version });
  }
  await page.goto("/#Quality%20Control/1-0");
  await page.reload();
  const publish = page.locator("form").filter({has: page.getByRole("heading", { name: "Publish buyer QC template" })});
  await publish.getByLabel("Template name").fill("PO-7801 final QA");
  await publish.getByLabel("Inspection stage").selectOption("Final");
  for (const [name, value] of Object.entries({ sample: "50", major_aql: "2.5", minor_aql: "4", accept_major: "3", accept_minor: "5" })) {
    await publish.locator('input[name="' + name + '"]').fill(value);
  }
  await publish.getByLabel("Checklist items, one per line").fill("Labels match tech pack");
  await publish.getByRole("button", {name: "Publish template"}).click();
  await expect(page.getByText("Buyer QC template published", {exact: true})).toBeVisible();
  const inspection = page.locator("form").filter({has: page.getByRole("heading", {name: "Inspection", exact: true})});
  await inspection.locator('select[name="stage"]').selectOption("Final");
  await expect(inspection.getByRole("option", { name: /PO-7801 final QA/ })).toHaveCount(1);
  await inspection.getByLabel("Buyer QC template").selectOption("1");
  await inspection.getByLabel("Labels match tech pack").selectOption("Pass");
  await expect(inspection.locator('input[name="sample"]')).toHaveValue("50");
  for (const [name, value] of Object.entries({rejected:"0", measurement:"Chest", target:"34", actual:"34", tolerance:"1"})) {
    await inspection.locator('input[name="' + name + '"]').fill(value);
  }
  await inspection.getByRole("button", {name: "Save Inspection"}).click();
  await expect(page.getByText("Inspection saved", {exact: true})).toBeVisible();
  const records = await put("merch/read", scope);
  await put("merch/save", { ...scope, version: records.version, revision: records.rows.length,
    data: { kind: "Booking", consignment: "PO-7801-A", quantity: 700, mode: "Sea",
      forwarder: "QA forwarder", vessel_flight: "QA vessel", booking: "QA booking", etd: today, eta: today } });

  await page.goto("/#Shipment%20Management/1-0");
  await page.reload();
  await page.getByRole("button", { name: "Export documents", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Export documents", exact: true })).toBeVisible();
  await expect(page.getByRole("button", { name: "Sign off shipment release" })).toBeDisabled();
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
  await page.getByLabel("Release note").fill("Checked QC and cartons");
  await page.getByRole("button", { name: "Sign off shipment release" }).click();
  await expect(page.getByText("Commercial release signed off", {exact: true})).toBeVisible();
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

  const fabric = "PO-7801 Cotton rib";
  const supplier = "PO-7801 Fabric mill";
  const advanced = async (data: unknown) => {
    const previous = await (await page.request.get("/api/advanced")).json();
    return put("advanced", {version: previous.version, data});
  };
  const latestMerch = await put("merch/read", scope);
  await put("merch/save", { ...scope, version: latestMerch.version, revision: latestMerch.rows.length,
    data: { kind: "BOM", materials: [{category: "Fabric", item: fabric, supplier,
      unit: "m", consumption: "0.6", rate: "1.25"}] } });
  await advanced({kind: "Supplier", name: supplier, contact: "Mill desk", category: "Fabric"});
  const purchase = await advanced({kind: "Purchase order", ...scope, reference: "FABPO-7801",
    supplier, item: fabric, unit: "m", quantity: "200", unit_price: "1.25", due: today, track_rolls: true});
  const receive = (code: string) => advanced({kind: "Goods receipt", purchase: purchase.revision,
    reference: "DL-7801", quantity: "100", received: today, roll_id: "R-" + code, barcode: code,
    shade_lot: "NAVY-01", length_m: "100", width_cm: "150"});
  const pass = await receive("MP7801-PASS");
  const held = await receive("MP7801-HOLD");
  const inspect = (receipt: number, yards: number) => advanced({kind: "Fabric roll QC",
    receipt, event_date: today, inspected_m: "100", yards_4_points: yards,
    max_points_per_100_sq_yd: "40", notes: "Full roll inspection for PO-7801"});
  await inspect(pass.revision, 10);
  await inspect(held.revision, 40);

  await page.goto("/#Procurement");
  await page.reload();
  const search = page.getByRole("searchbox", { name: "Scan or search fabric barcode" });
  await search.fill("MP7801-HOLD");
  const heldRow = page.getByRole("row").filter({has: page.getByRole("cell", {name: "MP7801-HOLD", exact: true})});
  await expect(heldRow).toContainText("Hold");
  await expect(heldRow).toContainText("NAVY-01");
  await expect(page.getByRole("link", { name: "Download label / R-MP7801-PASS" })).toHaveCount(0);
  const [barcode] = await Promise.all([
    page.waitForEvent("download"),
    page.getByRole("link", { name: "Download label / R-MP7801-HOLD" }).click(),
  ]);
  expect(barcode.suggestedFilename()).toBe("R-MP7801-HOLD.pdf");
  expect(await barcode.failure()).toBeNull();

  await page.goto("/#BOM/1-0");
  await page.reload();
  await expect(page.getByText(/Available to reserve 100 m.*QC pending or held 100 m/)).toBeVisible();

});
