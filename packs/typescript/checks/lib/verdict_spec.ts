import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { count, listed, refuted, unproven } from "./verdict.ts";

describe("refuted", () => {
  it("names each place once", () =>
    assert.deepEqual(refuted({}, ["a"], [{ where: "a.ts" }, { where: "a.ts" }]).locations, [
      { path: "a.ts" },
    ]));
});

describe("unproven", () => {
  it("has no to_judge when there is nothing to judge", () =>
    assert.equal("to_judge" in unproven({}, ["a"], [{ places: [], text: "b" }]), false));

  it("gives the places to judge, and no locations", () => {
    const verdict = unproven({}, ["a"], [{ places: [{ where: "a.ts" }], text: "b" }]);
    assert.deepEqual(verdict.to_judge, [{ text: "b", locations: [{ path: "a.ts" }] }]);
    assert.deepEqual(verdict.locations, []);
  });
});

describe("words", () => {
  it("counts one and more", () => {
    assert.equal(count(1, "spec"), "1 spec");
    assert.equal(count(0, "spec"), "0 specs");
  });

  it("lists five, and says how many more there are", () => {
    assert.equal(listed(["1", "2", "3", "4", "5"]), "1, 2, 3, 4, 5");
    assert.equal(listed(["1", "2", "3", "4", "5", "6"]), "1, 2, 3, 4, 5 and 1 more");
  });
});
