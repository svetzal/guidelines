import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { fakeProject } from "./fake-repository.ts";
import { checkBunCoverage, checkCoverage } from "./gate-coverage.ts";

type Check = typeof checkCoverage;
const verdictOf = (check: Check, command: string, files: Record<string, string> = {}) => {
  const gates = JSON.stringify({ gates: [{ command }] });
  const { tree, project } = fakeProject({
    ".hone-gates.json": gates,
    "a_spec.ts": "",
    "package.json": "{}",
    ...files,
  });
  return check(tree, project);
};
const JEST = { "jest.config.js": "x = { coverageThreshold: {} }" };
const VITEST = { "vitest.config.ts": "x = { coverage: { thresholds: { lines: 80 } } }" };
const BUN = { "bunfig.toml": "[test]\ncoverageThreshold = 0.8" };

describe("checkCoverage", () => {
  it("finds nothing wrong when a gate measures coverage and compares it", () => {
    const cases: [string, Record<string, string>][] = [
      ["jest --coverage", JEST],
      ["vitest run --coverage", VITEST],
      ["bun test --coverage", BUN],
      ["bun test", { "bunfig.toml": "[test]\ncoverage = true\ncoverageThreshold = 0.8" }],
      ["c8 --check-coverage --lines 80 node --test", {}],
      ["node --test --experimental-test-coverage --test-coverage-lines=80", {}],
      ["npm test -- --coverage", { ...JEST, "package.json": '{"scripts":{"test":"jest"}}' }],
    ];
    for (const [command, files] of cases)
      assert.equal(verdictOf(checkCoverage, command, files).followed, null, command);
  });

  it("refutes gates that measure nothing, or compare it with nothing", () => {
    assert.match(verdictOf(checkCoverage, "jest", JEST).evidence.join(), /no gate measures/);
    assert.match(verdictOf(checkCoverage, "jest --coverage").evidence.join(), /no threshold/);
    for (const command of [
      "jest",
      "jest --coverage=false",
      "bun test --coverage",
      "vitest run --coverage",
      "jest --coverage || true",
    ])
      assert.equal(
        verdictOf(checkCoverage, command, command.includes("||") ? JEST : {}).followed,
        false,
        command,
      );
  });

  it("cannot tell when the settings come from a package, or the runner is another one", () => {
    const shared = { "jest.config.js": 'import x from "@shop/jest-preset";' };
    assert.equal(verdictOf(checkCoverage, "jest --coverage", shared).followed, null);
    assert.equal(verdictOf(checkCoverage, "tap").followed, null);
  });

  it("does not apply without tests of modules", () => {
    const { tree, project } = fakeProject({ "a.ts": "" });
    assert.equal(checkCoverage(tree, project).applicable, false);
    const browser = fakeProject({ "a_spec.ts": 'import { test } from "@playwright/test";' });
    assert.equal(checkCoverage(browser.tree, browser.project).applicable, false);
  });
});

describe("checkBunCoverage", () => {
  it("wants the runner of Bun", () => {
    assert.equal(verdictOf(checkBunCoverage, "bun test --coverage", BUN).followed, null);
    assert.equal(verdictOf(checkBunCoverage, "jest --coverage", JEST).followed, false);
    assert.equal(
      verdictOf(checkBunCoverage, "bun test --coverage --only-failures", {}).followed,
      false,
    );
  });
});
