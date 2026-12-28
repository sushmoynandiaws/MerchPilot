import { expect, test } from "@playwright/test";

test("phase four planning and simulations use the selected ERP references", async ({
  page,
}) => {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  await page.setViewportSize({ width: 1440, height: 960 });
  await page.goto("/#Factory%20Sourcing");
  const button = (name: string) =>
    page.getByRole("button", { name, exact: true });
  await expect(button("Factory capacity plan")).toBeVisible();
  const read = async () => await (await page.request.get("/api/data")).json();
  const save = async (path: string, data: unknown) => {
    const r = await page.request.post("/api/" + path, {
      data,
      headers: { "X-MerchPilot": "1" },
    });
    expect(r.ok(), await r.text()).toBe(true);
    return r.json();
  };
  const initial = await read();
  const factory = initial.orders[0].factory;
  const model = await save("merch/read", {});
  await save("merch/save", {
    version: model.version,
    revision: model.rows.length,
    data: {
      kind: "Capacity",
      factory,
      specialization: "Tee",
      certificates: "Audit",
      expiry: "2099-01-20",
      rating: 4,
      start: initial.today,
      end: "2099-01-01",
      capacity: 10000,
      booked: 120,
      attachment: "data:application/pdf;base64,JVBERi0xLjQKJSVFT0Y=",
    },
  });
  await button("Factory capacity plan").click();
  await expect(
    page.getByRole("heading", { name: "Factory capacity", exact: true }),
  ).toBeVisible();
  await expect(
    page.getByRole("cell", { name: "120", exact: true }),
  ).toBeVisible();
  await page.screenshot({ path: "test-results/phase4-capacity.png" });
  await button("Procurement").click();
  await button("Supplier performance").click();
  await expect(
    page.getByRole("heading", { name: "Purchase and receipt evidence" }),
  ).toBeVisible();
  await page
    .getByRole("combobox", { name: "PO due period" })
    .selectOption("90");
  await expect(
    page.getByRole("heading", { name: "Supplier performance", exact: true }),
  ).toBeVisible();

  const payload = {
    ref: "PO-UI-PROFIT",
    buyer: initial.orders[0].buyer,
    factory,
    owner: initial.orders[0].owner,
    date: initial.today,
    lines: [
      {
        style: "Test garment",
        color: "Navy",
        qty: 100,
        price: "6.00",
        currency: "USD",
        delivery: initial.today,
        sizes: { M: 100 },
      },
    ],
  };
  const created = await save("orders", payload);
  const ref = { order: created.id, line: 0 };
  const merch = (revision: unknown, data: unknown) =>
    save("merch/save", { ...ref, revision, version: 1, data });
  await merch(0, {
    kind: "BOM",
    materials: [
      {
        category: "Fabric",
        item: "Cotton",
        supplier: "Mill",
        unit: "kg",
        consumption: "0.5",
        rate: "4",
      },
    ],
  });
  await merch(1, { kind: "Costing", cm: "2", offer: "6" });
  await page.goto("/#Costing/" + created.id + "-0");
  await expect(
    page.getByRole("heading", { name: "Profit simulator", exact: true }),
  ).toBeVisible();
  await page.getByLabel("Scenario quantity").fill("200");
  await page.getByLabel("Selling price per piece").fill("7.0000");
  await button("Calculate profit").click();
  await expect(page.locator(".impact-grid")).toContainText("USD 600.0000");
  await page.setViewportSize({ width: 390, height: 844 });
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(390);
  await page
    .locator(".impact-grid")
    .screenshot({ path: "test-results/phase4-profit.png" });

  await page.goto("/#Shipment%20Management/prediction/" + created.id + "-0");
  await expect(page.locator(".planning-record")).toContainText("Blocked");
  await expect(page.locator(".planning-record")).toContainText(
    "pending approval",
  );
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(390);
  await page.screenshot({ path: "test-results/phase4-forecast-phone.png" });
  expect(errors).toEqual([]);
});
