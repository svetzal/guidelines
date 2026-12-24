import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { parseJson, parseJsonc, valueAt } from "./json.ts";

describe("parseJson", () => {
  it("reads past a byte order mark", () => assert.deepEqual(parseJson("\uFEFF[1]"), [1]));
  it("gives nothing for what is not JSON", () => assert.equal(parseJson("{"), undefined));
});

describe("parseJsonc", () => {
  it("reads past comments and trailing commas, and keeps those in strings", () =>
    assert.deepEqual(parseJsonc('{ // no\n "a": "// ,]", /* no */ "b": [1, 2,], }'), {
      a: "// ,]",
      b: [1, 2],
    }));
});

describe("valueAt", () => {
  it("follows the keys, and gives nothing where one is not there", () => {
    assert.equal(valueAt({ a: { b: false } }, "a", "b"), false);
    assert.equal(valueAt({ a: 1 }, "a", "b"), undefined);
  });
});
