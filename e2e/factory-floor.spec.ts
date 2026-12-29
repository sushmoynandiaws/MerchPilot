import { expect, test } from "@playwright/test";

const floorTest = test.extend({ baseURL: "http://127.0.0.1:8136" });

floorTest("PO-7801 offline splits, conflicts, QC holds, merges and station output sync once", async ({ page, context, browser }) => {
  test.setTimeout(105000);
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
  const floor = async (data: Record<string, unknown>) => {
    const response = await page.request.post("/api/factory-floor", { data: { data }, headers: { "X-MerchPilot": "1" } });
    expect(response.ok(), await response.text()).toBe(true);
    return response.json();
  };
  const operations = [
    { code: "COL", name: "Collar", machine: "Lockstitch", smv: "0.5" },
    { code: "SLV", name: "Sleeve join", machine: "Overlock", smv: "1.5" },
  ];
  for (const i of [2, 3, 4]) {
    const person = await floor({ kind: "Register operator", factory: "Delta Knits", code: "MP-0" + i,
      name: "Operator " + i, hourly: 75, overtime_hourly: 150 });
    for (const op of i === 2 ? operations : [operations[1]]) {
      await floor({ kind: "Record operator skill", worker: person.id, code: op.code, machine: op.machine,
        level: "Qualified", evidence: "IE test assessment" });
    }
  }
  await page.goto("/#Factory%20floor/1-0");
  await button("Skill matrix").click();
  await page.getByLabel("Skill operator").selectOption({ label: "MP-01 · Test operator" });
  await page.getByLabel("Skill operation code").fill("COL");
  await page.getByLabel("Skill machine").fill("Lockstitch");
  await page.getByLabel("Assessment evidence").fill("IE supervisor");
  await button("Save qualification").click();
  await expect(page.getByText("IE supervisor", { exact: true })).toBeVisible();
  await page.goto("about:blank");
  await login("reviewer");
  await page.goto("/#Factory%20floor/1-0");
  const allocation = form("Allocate work to a line");
  await allocation.getByLabel("Production line").fill("Line 04");
  await allocation.getByRole("combobox", { name: "Size", exact: true }).selectOption("M");
  await allocation.getByLabel("Allocated pieces").fill("200");
  await button("Allocate line").click();
  await button("Bulletins").click();
  for (const [i, op] of operations.entries()) {
    await button("Add operation").click();
    await page.getByLabel("Operation code " + (i + 1)).fill(op.code);
    await page.getByLabel("Station name " + (i + 1)).fill(op.name);
    await page.getByLabel("Machine " + (i + 1)).fill(op.machine);
    await page.getByLabel("Operation SMV " + (i + 1)).fill(op.smv);
  }
  await button("Save bulletin draft").click();
  await button("Approve bulletin").click();
  await expect(page.getByText("Approved revision 1 · 2 stations", { exact: true })).toBeVisible();
  await button("Shifts").click();
  await page.getByLabel("Shift name").fill("Shift A");
  await page.getByLabel("Shift start (Dhaka)").fill(yesterday + "T16:00");
  await page.getByLabel("Shift end (Dhaka)").fill(today + "T00:00");
  await page.getByLabel("Scheduled break start").fill(yesterday + "T20:00");
  const collar = page.getByLabel("Collar operators", { exact: true });
  const sleeve = page.getByLabel("Sleeve join operators", { exact: true });
  const operator2 = { label: "MP-02 · Operator 2" };
  const operator3 = { label: "MP-03 · Operator 3" };
  const operator4 = { label: "MP-04 · Operator 4" };
  const operator1 = { label: "MP-01 · Test operator" };
  await collar.selectOption([operator1, operator2]);
  await sleeve.selectOption([operator3, operator4]);
  await page.getByLabel("Target efficiency %").fill("80");
  await button("Save shift plan").click();
  await expect(page.getByText(/Target 448 pcs/)).toBeVisible();
  await expect(page.getByText("Capacity bottleneck · Sleeve join")).toBeVisible();
  await expect(page.getByText(/projected 96 pcs\/hour/)).toBeVisible();
  await button("Edit plan").click();
  await expect(sleeve.locator("option:checked")).toHaveCount(2);
  await collar.selectOption([operator1]);
  await sleeve.selectOption([operator2, operator3, operator4]);
  await button("Save shift plan").click();
  await expect(page.getByText(/Target 672 pcs/)).toBeVisible();
  await button("Edit plan").click();
  await collar.selectOption([operator1, operator2]);
  await sleeve.selectOption([operator3, operator4]);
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
  let barcode = await bundle.innerText();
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
      await scan.fill(barcode);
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
    if (stage === "Sewing") {
      await expect(button("Record Sewing")).toBeDisabled();
      await button("Release to stations").click();
      await expect(page.getByLabel("Station operator for Collar")).toBeVisible();
      await expect(page.getByRole("heading", { name: "Floor sync" })).toHaveCount(0);
      const device = await browser.newContext({ baseURL: "http://127.0.0.1:8136" });
      const deviceLogin = await device.request.post("/api/login", {
        data: { role: "reviewer", password: "" }, headers: { "X-MerchPilot": "1" },
      });
      expect(deviceLogin.ok()).toBe(true);
      const other = await device.newPage();
      await other.goto("/#Factory%20floor/1-0");
      await other.getByRole("button", { name: barcode, exact: true }).click();
      await device.setOffline(true);
      await other.getByText("Split bundle", { exact: true }).click();
      await other.getByLabel("Pieces to move").fill("55");
      await other.getByLabel("Split reason").fill("Second device requests a competing split");
      await other.getByRole("button", { name: "Create split labels" }).click();
      const competingLabel = await other.getByRole("row").filter({
        has: other.getByRole("cell", { name: "55", exact: true }),
      }).getByRole("button", { name: /^9[0-9]{23}$/ }).innerText();
      await other.getByLabel("Station operator for Collar").selectOption(operator1);
      await other.getByLabel("Station completion").fill(yesterday + "T17:32");
      await other.getByRole("button", { name: "Complete Collar", exact: true }).click();
      await expect(other.getByText("Offline / 2 pending")).toBeVisible();
      await context.setOffline(true);
      await expect(page.getByText("Offline / 0 pending")).toBeVisible();
      await scan.fill(barcode);
      await scan.press("Enter");
      await expect(page.getByText(barcode + " opened from the loaded line")).toBeVisible();
      await page.getByText("Split bundle", { exact: true }).click();
      await page.getByLabel("Pieces to move").fill("60");
      await page.getByLabel("Split reason").fill("Forty pieces need inspection");
      await button("Create split labels").click();
      await expect(page.getByText("Offline / 1 pending")).toBeVisible();
      const temporaryRow = page.getByRole("row").filter({
        has: page.getByRole("cell", { name: "60", exact: true }),
      });
      const temp = await temporaryRow.getByRole("button", { name: /^9[0-9]{23}$/ }).innerText();
      const [previewLabel] = await Promise.all([
        page.waitForEvent("popup"), temporaryRow.getByRole("button", { name: "Print temporary label" }).click(),
      ]);
      await expect(previewLabel.getByText(temp, { exact: true })).toBeVisible();
      await expect(previewLabel.locator("svg rect").first()).toBeVisible();
      await previewLabel.close();
      await scan.fill(temp);
      await scan.press("Enter");
      await expect(page.getByText(temp + " opened from the loaded line")).toBeVisible();
      await page.getByLabel("Station operator for Collar").selectOption(operator1);
      await page.getByLabel("Station completion").fill(yesterday + "T17:32");
      await button("Complete Collar").click();
      await expect(page.getByText("Offline / 2 pending")).toBeVisible();
      let splitRequests = 0;
      const requestIDs: string[] = [];
      await page.route("**/api/factory-floor", async route => {
        if (route.request().method() === "POST" && route.request().postDataJSON()?.data?.kind === "Split bundle") {
          splitRequests += 1;
          requestIDs.push(route.request().postDataJSON().sync.request);
          if (splitRequests === 1) {
            const committed = await route.fetch();
            expect(committed.status()).toBe(200);
            await route.abort("failed");
            return;
          }
        }
        await route.continue();
      });
      await context.setOffline(false);
      await expect(page.getByRole("status").filter({ hasText: "New bundle labels" })).toBeVisible({ timeout: 20000 });
      expect(splitRequests).toBe(2);
      expect(new Set(requestIDs).size).toBe(1);
      await page.unroute("**/api/factory-floor");
      await device.setOffline(false);
      await expect(other.getByText(/Waiting for a supervisor/)).toBeVisible({ timeout: 20000 });
      await button("Offline Sync Review Queue").click();
      await expect(page.getByText("Second device requests a competing split")).toBeVisible();
      await expect(page.getByRole("button", { name: "Apply pending action" })).toBeDisabled();
      await page.getByLabel("Resolution note").fill("Verified the 60/40 split on the line");
      await button("Keep recorded state").click();
      await expect(page.getByText(/Conflict #\d+ resolved/)).toBeVisible();
      await expect(other.getByText(/Supervisor kept the recorded state for conflict/)).toBeVisible({ timeout: 20000 });
      await expect(other.getByRole("button", { name: competingLabel, exact: true })).toHaveCount(0);
      expect((await page.request.get("/api/factory-floor/bundles/" + competingLabel)).status()).toBe(404);
      await button("Bundles").click();
      await device.close();
      const moving = await page.getByRole("row").filter({
        has: page.getByRole("cell", { name: "60", exact: true }),
      }).getByRole("button", { name: /^MPB-/ }).innerText();
      const held = await page.getByRole("row").filter({
        has: page.getByRole("cell", { name: "40", exact: true }),
      }).getByRole("button", { name: /^MPB-/ }).innerText();
      await button("Focus scanner").click();
      await scan.fill(barcode);
      await scan.press("Enter");
      await expect(page.getByText("Barcode replaced. Open the current labels.")).toBeVisible();
      await scan.fill(temp);
      await scan.press("Enter");
      await expect(page.getByText(temp + " mapped to " + moving)).toBeVisible();
      await expect(button("Complete Sleeve join")).toBeVisible();
      await button("Shifts").click();
      await expect(page.getByText(/Largest station queue.*Sleeve join.*60 pcs/)).toBeVisible();
      const collarRow = page.getByRole("row").filter({
        has: page.getByRole("rowheader", { name: "Collar", exact: true }),
      });
      await expect(collarRow.getByRole("cell", { name: "40", exact: true })).toHaveCount(2);
      await button("Bundles").click();
      await button(held).click();
      await expect(button("Complete Collar")).toBeDisabled();
      await context.setOffline(true);
      await expect(page.getByText("Offline / 0 pending")).toBeVisible();
      await page.getByLabel("QC result").selectOption("Pass");
      await page.getByLabel("Inspection note").fill("QA cleared the forty");
      await button("Save partial bundle QC").click();
      await page.getByLabel("Station operator for Collar").selectOption(operator1);
      await page.getByLabel("Station completion").fill(yesterday + "T17:33");
      await button("Complete Collar").click();
      await page.getByText("Merge bundles", { exact: true }).click();
      await page.getByLabel("Bundle to merge").selectOption(moving);
      await page.getByLabel("Merge reason").fill("Both cleared Collar");
      await button("Create merged label").click();
      await expect(page.getByText("Offline / 3 pending")).toBeVisible();
      const mergeTemp = await page.getByRole("row").filter({
        has: page.getByRole("cell", { name: "100", exact: true }),
      }).getByRole("button", { name: /^9[0-9]{23}$/ }).innerText();
      const [mergedPreview] = await Promise.all([
        page.waitForEvent("popup"), page.getByRole("button", { name: "Print temporary label" }).click(),
      ]);
      await expect(mergedPreview.getByText(mergeTemp, { exact: true })).toBeVisible();
      await mergedPreview.close();
      await scan.fill(mergeTemp);
      await scan.press("Enter");
      await expect(page.getByText(mergeTemp + " opened from the loaded line")).toBeVisible();
      await context.setOffline(false);
      await expect(page.getByRole("status").filter({ hasText: "New bundle labels" })).toContainText("100 pcs", { timeout: 20000 });
      barcode = await page.getByRole("row").filter({
        has: page.getByRole("cell", { name: "100", exact: true }),
      }).getByRole("button", { name: /^MPB-/ }).innerText();
      await button("Shifts").click();
      await expect(page.getByText("Largest station queue · Sleeve join · 100 pcs")).toBeVisible();
      await button("Bundles").click();
      await page.getByLabel("Station operator for Sleeve join").selectOption(operator3);
      await page.getByLabel("Station completion").fill(yesterday + "T17:39");
      await button("Complete Sleeve join").click();
      await expect(page.getByText("All stations complete. Record Sewing output below.")).toBeVisible();
      await page.getByLabel("Production shift").selectOption({ index: 1 });
      await page.getByLabel("Completion time").fill(yesterday + "T17:40");
    }
    await page.getByRole("combobox", { name: "Operator", exact: true }).selectOption(stage === "Sewing" ? operator3 : operator1);
    await page.getByLabel("Work minutes").fill(stage === "Sewing" ? "200" : "25");
    await button("Record " + stage).click();
    await expect(button("Record " + stage)).toHaveCount(0);
  }
  await expect.poll(async () => (await order()).lines[0].counts.Packing, { timeout: 15000 }).toBe(100);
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
  await page.getByLabel("Report type").selectOption("Station WIP");
  const sleeveRow = page.getByRole("row").filter({ has: page.getByRole("cell", { name: "SLV", exact: true }) });
  await expect(sleeveRow.getByRole("cell", { name: "Capacity", exact: true })).toBeVisible();
  await expect(sleeveRow.getByRole("cell", { name: "100", exact: true })).toBeVisible();
  await expect(sleeveRow.getByRole("cell", { name: "0", exact: true }).first()).toBeVisible();

  await page.goto("/#Factory%20floor/1-0");
  await button("Shifts").click();
  await page.getByText("Shift closing · Awaiting count", { exact: true }).click();
  const physicalCounts = {
    "Opening WIP": "0", "Received": "100", "Transferred out": "99",
    "Returned": "0", "Rejected": "0", "Closing WIP": "0", "Closing QC hold": "0",
  };
  for (const [label, value] of Object.entries(physicalCounts)) {
    await page.getByLabel("Counted " + label, { exact: true }).fill(value);
  }
  await page.getByLabel("Count reference or note").fill("Shift sheet PO-7801");
  await button("Save closing count").click();
  await expect(page.getByText("Shift closing · Needs review")).toBeVisible();
  await page.getByLabel("Supervisor decision note").fill("Scan trail confirms the additional transfer");
  await button("Approve variance and close").click();
  await expect(page.getByText("Shift closing · Closed with variance")).toBeVisible();
  await page.goto("/#Reports");
  await page.getByLabel("Period").selectOption("7");
  await page.getByLabel("Report type").selectOption("Shift closing");
  const transfer = page.getByRole("row").filter({
    has: page.getByRole("cell", { name: "Transferred out", exact: true }),
  });
  for (const value of ["PO-7801", "Closed with variance", "100", "99", "-1"]) {
    await expect(transfer.getByRole("cell", { name: value, exact: true })).toBeVisible();
  }
});
