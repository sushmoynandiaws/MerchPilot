import { expect, test } from "@playwright/test";

const floorTest = test.extend({ baseURL: "http://127.0.0.1:8136" });

floorTest("PO-7801 shifts, bundle rework, production and payroll stay in sync", async ({ page }) => {
  test.setTimeout(60000);
  const login = async (role: string) => {
    const response = await page.request.post("/api/login", {
      data: { role, password: "" }, headers: { "X-MerchPilot": "1" },
    });
    expect(response.ok()).toBe(true);
  };
  await login("reviewer");
  const data = async () => (await page.request.get("/api/data")).json();
  const today = (await data()).today;
  const previous = new Date(today + "T00:00:00Z");
  previous.setUTCDate(previous.getUTCDate() - 1);
  const yesterday = previous.toISOString().slice(0, 10);
  const order = async () => (await data()).orders.find((row: { id: number }) => row.id === 1);
  const update = async (action: string, values: Record<string, unknown>) => {
    const response = await page.request.post("/api/orders/1", {
      data: { ...values, action, line: 0, version: (await order()).version },
      headers: { "X-MerchPilot": "1" },
    });
    expect(response.ok(), await response.text()).toBe(true);
  };
  await update("document", { kind: "Supplier", values: { qty: 1200 }, text: "Confirm revised 1200 pieces" });
  await update("approve", { fields: (await order()).lines[0].eligible, reason: "Factory confirmed revised qty" });
  let line = (await order()).lines[0];
  while (line.sample !== "Approved") {
    await update("sample", { stage: line.nextStages[0], reason: "Approved sample" });
    line = (await order()).lines[0];
  }
  const button = (name: string) => page.getByRole("button", { name, exact: true });
  const form = (name: string) => page.locator("form").filter({ has: page.getByRole("heading", { name, exact: true }) });
  await login("manager");
  await page.goto("/#Factory%20floor/1-0");
  await button("Attendance").click();
  const worker = form("Register an operator");
  await worker.getByLabel("Operator code").fill("MP-01");
  await worker.getByLabel("Operator name").fill("Test operator");
  await worker.getByLabel("Factory").selectOption("Delta Knits");
  await worker.getByLabel("Hourly rate (BDT)", { exact: true }).fill("75");
  await worker.getByLabel("Overtime hourly rate (BDT)").fill("150");
  await worker.getByRole("button", { name: "Register operator" }).click();
  await expect(page.getByText("Worker saved", { exact: true })).toBeVisible();
  const attendance = form("Daily attendance");
  await attendance.getByRole("combobox", { name: "Operator", exact: true }).selectOption({ label: "MP-01 · Test operator" });
  await attendance.getByLabel("Regular paid minutes").fill("480");
  await attendance.getByLabel("Overtime minutes").fill("60");
  await attendance.getByLabel("Attendance note").fill("Signed time sheet");
  await button("Save attendance").click();
  await button("Approve attendance").click();
  await expect(page.getByRole("cell", { name: "Approved", exact: true })).toBeVisible();
  await page.goto("about:blank");
  await login("reviewer");
  await page.goto("/#Factory%20floor/1-0");
  const allocation = form("Allocate work to a line");
  await allocation.getByLabel("Production line").fill("Line 04");
  await allocation.getByRole("combobox", { name: "Size", exact: true }).selectOption("M");
  await allocation.getByLabel("Allocated pieces").fill("200");
  await button("Allocate line").click();
  await button("Shifts").click();
  await page.getByLabel("Shift name").fill("Shift A");
  await page.getByLabel("Shift start (Dhaka)").fill(yesterday + "T16:00");
  await page.getByLabel("Shift end (Dhaka)").fill(today + "T00:00");
  await page.getByLabel("Planned operators").fill("4");
  await page.getByLabel("Scheduled break start").fill(yesterday + "T20:00");
  for (const [index, name, smv] of [[1, "Collar", "0.5"], [2, "Sleeve join", "1.5"]]) {
    await button("Add station").click();
    await page.getByLabel("Station " + index + " name").fill(String(name));
    await page.getByLabel("Station " + index + " operators").fill("2");
    await page.getByLabel("Station " + index + " SMV").fill(String(smv));
  }
  await page.getByLabel("SMV per piece").fill("2");
  await page.getByLabel("Target efficiency %").fill("80");
  await button("Save shift plan").click();
  await expect(page.getByText(/Target 448 pcs/)).toBeVisible();
  await expect(page.getByText("Capacity bottleneck · Sleeve join")).toBeVisible();
  await expect(page.getByText(/projected 96 pcs\/hour/)).toBeVisible();
  await button("Edit plan").click();
  await expect(page.getByLabel("Station 2 name")).toHaveValue("Sleeve join");
  await page.getByLabel("Station 1 operators").fill("1");
  await page.getByLabel("Station 2 operators").fill("3");
  await button("Save shift plan").click();
  await expect(page.getByText(/Target 672 pcs/)).toBeVisible();
  await button("Edit plan").click();
  await page.getByLabel("Station 1 operators").fill("2");
  await page.getByLabel("Station 2 operators").fill("2");
  await button("Save shift plan").click();
  await expect(page.getByText(/Target 448 pcs/)).toBeVisible();
  await page.getByLabel("Downtime start (Dhaka)").fill(yesterday + "T17:00");
  await page.getByLabel("Downtime end (Dhaka)").fill(yesterday + "T17:30");
  await page.getByLabel("Station causing line stop").selectOption("Sleeve join");
  await page.getByLabel("Stop note").fill("Machine reset");
  await button("Log downtime").click();
  await expect(page.getByText(/After downtime 416 pcs/)).toBeVisible();
  await button("Bundles").click();
  await page.getByLabel("Bundle pieces").fill("100");
  await button("Create bundle").click();
  const bundle = page.getByRole("button", { name: /^MPB-/ });
  await expect(bundle).toHaveCount(1);
  const barcode = await bundle.innerText();
  const [download] = await Promise.all([
    page.waitForEvent("download"), page.getByRole("link", { name: "Label PDF" }).click(),
  ]);
  expect(download.suggestedFilename()).toMatch(/^MPB-\d+\.pdf$/);
  await page.getByRole("combobox", { name: "Thermal label size" }).selectOption("4x2");
  const print = page.getByRole("link", { name: "Print label" });
  await expect(print).toHaveAttribute("target", "_blank");
  const preview = await page.request.get((await print.getAttribute("href"))!);
  expect(preview.status()).toBe(200);
  expect(preview.headers()["content-disposition"]).toBe('inline; filename="' + barcode + '.pdf"');
  expect((await preview.body()).subarray(0, 4).toString()).toBe("%PDF");

  const orderLine = page.getByRole("combobox", { name: "Factory order line" });
  await orderLine.selectOption("2-0");
  await button("Focus scanner").click();
  const scan = page.getByRole("textbox", { name: "Bundle barcode" });
  await expect(scan).toBeFocused();
  await scan.pressSequentially("]C0" + barcode);
  await scan.press("Enter");
  await expect(orderLine).toHaveValue("1-0");
  await expect(page.getByRole("status").filter({ hasText: barcode + " opened" })).toBeVisible();
  expect((await order()).lines[0].counts.Cutting).toBe(0);
  for (const stage of ["Cutting", "Sewing", "Finishing", "Packing"]) {
    if (stage === "Finishing") {
      await page.getByLabel("QC result").selectOption("Hold");
      await page.getByLabel("Inspection note").fill("Fix labels");
      await button("Save bundle QC").click();
      await expect(page.getByRole("cell", { name: "QC hold" })).toBeVisible();
      await button("Focus scanner").click();
      await scan.pressSequentially(barcode);
      await scan.press("Enter");
      await expect(page.getByRole("status").filter({ hasText: barcode + " opened" })).toBeVisible();
      await expect(button("Record Finishing")).toHaveCount(0);
      await page.getByLabel("Defect").fill("Wrong care label");
      await page.getByLabel("Pieces to rework").fill("12");
      await page.getByLabel("Repair instructions").fill("Attach correct label");
      await button("Open rework").click();
      await page.getByLabel("Repair operator").selectOption({ label: "MP-01 · Test operator" });
      await page.getByLabel("Repair minutes").fill("15");
      await page.getByLabel("Repair details").fill("Replaced labels");
      await button("Complete rework").click();
      await page.getByLabel("QC result").selectOption("Pass");
      await page.getByLabel("Inspection note").fill("Labels fixed");
      await button("Save QA reinspection").click();
    }
    await page.getByRole("combobox", { name: "Operator", exact: true }).selectOption({ label: "MP-01 · Test operator" });
    if (stage === "Sewing") {
      await page.getByLabel("Production shift").selectOption({ index: 1 });
      await page.getByLabel("Completion time").fill(yesterday + "T17:40");
    }
    await page.getByLabel("Work minutes").fill(stage === "Sewing" ? "200" : "25");
    await button("Record " + stage).click();
    await expect(button("Record " + stage)).toHaveCount(0);
  }
  expect((await order()).lines[0].counts.Packing).toBe(100);
  await button("Shifts").click();
  await expect(page.getByText(/Actual 100 pcs · Variance -348 pcs/)).toBeVisible();
  await page.getByText("Hourly target vs actual", { exact: true }).click();
  const hour = page.getByRole("row").filter({ hasText: yesterday + " 17:00" });
  for (const value of ["64", "32", "100", "68", "30 min · Machine (Sleeve join)"]) {
    await expect(hour).toContainText(value);
  }
  await expect(page.getByText(/Downtime 30 min · Rework 12 pcs · QA cleared 12 pcs · Repair 15 min/)).toBeVisible();
  await button("Productivity").click();
  await expect(page.getByRole("row").filter({ hasText: "Packing" })).toContainText("240");
  await button("Payroll").click();
  const payroll = form("Post payroll from approved attendance");
  await payroll.getByRole("combobox", { name: "Operator", exact: true }).selectOption({ label: "MP-01 · Test operator" });
  await payroll.getByLabel("Period start").fill(today);
  await payroll.getByLabel("Period end").fill(today);
  await payroll.getByLabel("Approval reference").fill("QA PAY-7801");
  await button("Post payroll").click();
  await expect(page.getByText(/Net BDT 750.00/)).toBeVisible();
  await page.getByRole("link", { name: "Open General Ledger" }).click();
  await button("Account journal").click();
  await expect(page.getByRole("row").filter({ hasText: "Payroll accrual" })).toHaveCount(2);
  await page.goto("/#Reports");
  await page.getByLabel("Period").selectOption("7");
  await page.getByLabel("Report type").selectOption("Shift performance");
  const shift = page.getByRole("row").filter({ hasText: "Shift A" });
  for (const value of ["PO-7801", "448", "416", "100", "Machine", "12", "15", "Sleeve join"]) {
    await expect(shift.getByRole("cell", { name: value, exact: true }).first()).toBeVisible();
  }
  await page.getByLabel("Report type").selectOption("Hourly production");
  for (const value of ["32", "100", "68", "Machine (Sleeve join)"]) {
    await expect(hour.getByRole("cell", { name: value, exact: true })).toBeVisible();
  }
});
