import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { DEFAULTS, readSettings } from "./runner-settings.ts";

const texts = (source: string): string[] => readSettings(source).patterns.map((one) => one.text);

describe("readSettings", () => {
  it("reads the patterns of each key", () => {
    assert.deepEqual(texts('module.exports = { testMatch: ["a", "b"], verbose: true };'), [
      "a",
      "b",
    ]);
    assert.deepEqual(texts('defineConfig({ test: { include: ["a"], exclude: ["b"] } })'), ["a"]);
    assert.deepEqual(readSettings("export default { testMatch: /_spec/i }").patterns, [
      { kind: "regex", text: "_spec", flags: "i" },
    ]);
    assert.equal(readSettings('{"testRegex":"x"}').patterns[0]?.kind, "regex");
  });

  it("reads JSON, and settings that are assigned", () => {
    assert.deepEqual(texts('{"testMatch":["a"]}'), ["a"]);
    assert.deepEqual(texts('config.testMatch = ["a"];'), ["a"]);
  });

  it("reads the projects inside the settings", () =>
    assert.deepEqual(texts('({ projects: [{ testMatch: "a" }, { testMatch: "b" }] })'), [
      "a",
      "b",
    ]));

  it("leaves out comments, and an include that is not about tests", () =>
    assert.deepEqual(
      texts(`({ // include: ["a"]
        test: { coverage: { include: ["b"] }, include: ["c"] },
        optimizeDeps: { include: ["d"] } })`),
      ["c"],
    ));

  it("adds the defaults of Vitest where the settings do", () => {
    const { patterns, complete } = readSettings('({ include: [...configDefaults.include, "a"] })');
    assert.deepEqual(patterns, [...DEFAULTS.vitest, { kind: "glob", text: "a" }]);
    assert.equal(complete, true);
  });

  it("names the other files that have settings", () =>
    assert.deepEqual(
      readSettings(
        'import a from "./shared";\nexport default { preset: "<rootDir>/../b", extends: "../c" };',
      ).more,
      ["./shared", "./../b", "../c"],
    ));

  for (const source of [
    "({ testMatch: patterns })",
    "({ include: [`${folder}/**`] })",
    "({ testMatch, verbose: true })",
    '({ preset: "@shop/jest" })',
    'import shared from "@shop/vitest-config";',
  ])
    it(`says that a part cannot be read in ${source}`, () =>
      assert.equal(readSettings(source).complete, false));

  for (const source of [
    'import { defineConfig } from "vitest/config";',
    'import paths from "vite-tsconfig-paths";',
    '({ preset: "ts-jest" })',
    "",
  ])
    it(`says that nothing is hidden in ${JSON.stringify(source)}`, () =>
      assert.equal(readSettings(source).complete, true));
});
