import assert from "node:assert/strict";

/** What every price list keeps to. Its specs share it. */
export const keepsPrices = (withTax: (cents: number, rate: number) => number): void =>
  assert.equal(withTax(100, 0), 100);
