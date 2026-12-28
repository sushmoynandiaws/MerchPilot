import { expect, test } from "@playwright/test";

test("temporary merge protection verification", () => {
  expect(false, "Intentional failure to verify GitHub blocks the merge").toBe(true);
});
