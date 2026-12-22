import { describe, expect, it } from "bun:test";
import { withTax } from "../tax";

describe("withTax", () => {
  it("adds the tax", () => expect(withTax(100, 0.13)).toBe(113));
});
