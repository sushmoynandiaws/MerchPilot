import { expect, test } from "@playwright/test";

test("temporary release-gate failure probe", () => {
  expect(false, "Intentional failure to verify production remains on the previous commit").toBe(true);
});
