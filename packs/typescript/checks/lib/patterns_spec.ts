import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { matches } from "./patterns.ts";

const finds = (text: string, path: string): boolean => matches({ kind: "glob", text }, path);

describe("matches, with a glob", () => {
  for (const pattern of [
    "**/*_spec.ts",
    "src/**/*_spec.ts",
    "<rootDir>/src/**/*_spec.ts",
    "./src/**/*_spec.{ts,tsx}",
    "../src/*_spec.ts",
    "**/*{.,_}spec.ts",
    "**/*[._]@(test|spec).?(c|m)[jt]s?(x)",
    "**/*spec.ts",
    "src/**",
  ])
    it(`${pattern} finds src/pricing_spec.ts`, () =>
      assert.equal(finds(pattern, "src/pricing_spec.ts"), true));

  for (const pattern of [
    "**/?(*.)+(spec|test).ts",
    "**/*.{test,spec}.?(c|m)[jt]s?(x)",
    "**/__tests__/**/*.ts",
    "lib/**/*_spec.ts",
    "**/*[!_]spec.ts",
    "!**/*_spec.ts",
  ])
    it(`${pattern} does not find src/pricing_spec.ts`, () =>
      assert.equal(finds(pattern, "src/pricing_spec.ts"), false));

  it("finds a file with a dot before the word, in the folder of a package", () =>
    assert.equal(finds("src/**/*.{test,spec}.ts", "packages/a/src/x.test.ts"), true));

  it("finds everything when it cannot be read, so that it gives no fault", () =>
    assert.equal(finds("**/*{_spec.ts", "src/pricing.ts"), true));
});

describe("matches, with a regular expression", () => {
  const finds = (text: string): boolean =>
    matches({ kind: "regex", text, flags: "g" }, "src/pricing_spec.ts");

  it("looks anywhere in the path", () => assert.equal(finds(String.raw`(_|\.)spec\.ts$`), true));
  it("keeps to the dot", () => assert.equal(finds(String.raw`.*\.spec\.ts$`), false));
  it("can name a folder", () => assert.equal(finds("/src/.*spec"), true));
});
