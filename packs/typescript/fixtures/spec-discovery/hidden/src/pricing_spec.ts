import { describe, expect, it } from "@jest/globals";
import { withTax } from "./pricing.ts";

describe("withTax", () => {
  it("adds the tax", () => expect(withTax(100, 0.13)).toBe(113));
});
