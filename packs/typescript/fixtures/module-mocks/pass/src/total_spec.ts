import { expect, it } from "vitest";
import { total } from "./total.ts";

// No vi.mock("./rates.ts") here: the rates are handed over.
it("adds the tax, and does not need vi.mock('./rates.ts')", () => {
  expect(total(100, "CA", { of: () => 0.13 })).toBe(113);
});
