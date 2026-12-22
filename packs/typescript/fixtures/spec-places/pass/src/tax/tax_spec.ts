import { describe, expect, it } from "bun:test";
import { withTax } from "./index.ts";

describe("withTax", () => {
  it("adds the tax", () => expect(withTax(100, 0.13)).toBe(113));
});
