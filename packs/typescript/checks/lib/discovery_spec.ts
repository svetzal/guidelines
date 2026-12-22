import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { discover, isConfigOf } from "./discovery.ts";
import { fakeTree } from "./fake-tree.ts";

const SPEC = "src/pricing_spec.ts";
const uses = (test: string, more: object = {}): string =>
  JSON.stringify({ scripts: { test }, ...more });
const stateOf = (files: Record<string, string>, spec = SPEC): string | undefined =>
  discover(fakeTree({ [spec]: "", ...files }), [spec])[0]?.state;

describe("discover", () => {
  for (const runner of ["jest", "vitest", "playwright"])
    it(`knows that ${runner} does not look for _spec by itself`, () =>
      assert.equal(stateOf({ "package.json": uses(`${runner} test`) }), "missed"));

  it("knows that Jest runs all that is in __tests__", () =>
    assert.equal(
      stateOf({ "package.json": uses("jest") }, "src/__tests__/pricing_spec.ts"),
      "found",
    ));

  it("knows that bun test finds _spec", () =>
    assert.equal(stateOf({ "package.json": uses("bun test") }), "found"));

  it("reads the settings of the runner", () =>
    assert.equal(
      stateOf({
        "package.json": uses("vitest"),
        "vitest.config.ts": 'export default { test: { include: ["src/**/*_spec.ts"] } };',
      }),
      "found",
    ));

  it("reads the settings of Jest in package.json", () =>
    assert.equal(
      stateOf({ "package.json": uses("jest", { jest: { testRegex: "_spec" } }) }),
      "found",
    ));

  it("takes a script that names the specs", () =>
    assert.equal(stateOf({ "package.json": uses("jest --testMatch '**/*_spec.ts'") }), "found"));

  it("names the settings that have to change", () => {
    const files = {
      [SPEC]: "",
      "package.json": uses("jest"),
      "jest.config.js": "module.exports = {};",
    };
    assert.deepEqual(discover(fakeTree(files), [SPEC]), [
      { spec: SPEC, state: "missed", runner: "jest", settings: "jest.config.js" },
    ]);
  });

  it("follows the settings into another file", () => {
    const shared = 'export default { test: { include: ["**/*_spec.ts"] } };';
    const files = {
      "packages/a/package.json": uses("vitest"),
      "packages/a/vitest.config.ts": 'import shared from "../../vitest.shared";',
      "vitest.shared.ts": shared,
    };
    assert.equal(stateOf(files, "packages/a/a_spec.ts"), "found");
  });

  it("reads the file that a script names", () => {
    const files = {
      "package.json": uses("jest --config ./conf/unit.json"),
      "conf/unit.json": '{"testRegex":"_spec"}',
    };
    assert.equal(stateOf(files), "found");
  });

  it("does not know when a named file is not there", () =>
    assert.equal(stateOf({ "package.json": uses("jest -c ../shared/jest.json") }), "unknown"));

  it("does not know when the settings come from a package", () =>
    assert.equal(
      stateOf({
        "package.json": uses("jest"),
        "jest.config.js": 'module.exports = { preset: "@shop/jest" };',
      }),
      "unknown",
    ));

  it("goes by the nearest package.json", () => {
    const files = { "package.json": uses("jest"), "apps/a/package.json": uses("bun test") };
    assert.equal(stateOf(files, "apps/a/a_spec.ts"), "found");
    assert.equal(stateOf(files, "apps/b/b_spec.ts"), "missed");
  });

  it("does not know the runner without a package.json", () =>
    assert.equal(stateOf({}), "no runner known"));

  it("asks the settings of Playwright only about browser tests", () => {
    const files = {
      "package.json": uses("bun test && playwright test"),
      [SPEC]: 'import { test } from "bun:test";',
      "e2e/buy_spec.ts": 'import { test } from "@playwright/test";',
    };
    const states = discover(fakeTree(files), [SPEC, "e2e/buy_spec.ts"]).map((one) => one.state);
    assert.deepEqual(states, ["found", "missed"]);
  });
});

describe("isConfigOf", () => {
  it("knows the settings of Vite as those of Vitest", () => {
    assert.equal(isConfigOf("vitest", "a/vite.config.mts"), true);
    assert.equal(isConfigOf("jest", "a/vite.config.mts"), false);
  });
  for (const name of [
    "jest.config.js",
    "jest.unit.config.ts",
    "jest.preset.js",
    "jest.config.e2e.json",
  ])
    it(`takes ${name}`, () => assert.equal(isConfigOf("jest", name), true));
  it("leaves out a module that only has the name of the runner", () =>
    assert.equal(isConfigOf("playwright", "src/playwright.ts"), false));
});
