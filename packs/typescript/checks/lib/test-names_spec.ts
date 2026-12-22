import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { fakeTree } from "./fake-tree.ts";
import { checkTestNames } from "./test-names.ts";

const check = (files: Record<string, string>) => checkTestNames(fakeTree(files));
const BUN = '{"scripts":{"test":"bun test"}}';

describe("checkTestNames", () => {
  it("does not apply without tests", () =>
    assert.equal(check({ "src/a.ts": "" }).applicable, false));

  it("finds nothing wrong when every name ends in _spec", () => {
    const verdict = check({ "package.json": BUN, "a_spec.ts": "" });
    assert.equal(verdict.followed, null);
    assert.equal(verdict.to_judge, undefined);
  });

  it("refutes any other name, and says what the name should be", () => {
    const verdict = check({ "package.json": BUN, "a_spec.ts": "", "b.test.ts": "" });
    assert.equal(verdict.followed, false);
    assert.deepEqual(verdict.locations, [{ path: "b.test.ts" }]);
    assert.deepEqual(verdict.evidence, [
      "1 test file with a name that does not end in _spec: b.test.ts (should be b_spec.ts)",
    ]);
  });

  it("refutes specs that the runner does not find, at its settings", () => {
    const verdict = check({
      "package.json": '{"devDependencies":{"vitest":"4"}}',
      "a_spec.ts": "",
      "b_spec.ts": "",
    });
    assert.equal(verdict.followed, false);
    assert.deepEqual(verdict.locations, [{ path: "package.json" }]);
    assert.match(verdict.evidence.join(), /vitest does not run 2 specs.*a_spec\.ts, b_spec\.ts/);
  });

  it("asks a person about settings that it cannot read", () => {
    const verdict = check({
      "package.json": '{"scripts":{"test":"jest"}}',
      "jest.config.js": "module.exports = { testMatch: patterns };",
      "a_spec.ts": "",
    });
    assert.equal(verdict.followed, null);
    assert.deepEqual(verdict.to_judge?.[0]?.locations, [{ path: "a_spec.ts" }]);
  });

  it("says when no package.json shows the runner, or one is not JSON", () => {
    assert.match(
      check({ "a_spec.ts": "" }).evidence.join(),
      /no package\.json shows which runner runs 1 spec/,
    );
    assert.match(
      check({ "package.json": "{", "a_spec.ts": "" }).evidence.join(),
      /not JSON.*package\.json/,
    );
  });
});
