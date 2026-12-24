import { expect, it, mock } from "bun:test";

mock.module("../src/rates.ts", () => ({ rateOf: () => 0.13 }));

it("adds the tax", async () => {
  const { total } = await import("../src/total.ts");
  expect(total(100, "CA")).toBe(113);
});
