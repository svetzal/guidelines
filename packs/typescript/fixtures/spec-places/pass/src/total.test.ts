import { describe, expect, it } from "bun:test";
import { Total } from "./total.tsx";

describe("Total", () => {
  it("adds the tax", () => expect(Total(100, 0.13)).toBe(113));
});
