import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { foldersUpFrom, inOrder, isOwnFolder, pathFrom, resolveImport } from "./tree.ts";

describe("isOwnFolder", () => {
  for (const name of ["src", "test", "__tests__", "packages"])
    it(`goes into ${name}`, () => assert.equal(isOwnFolder(name), true));
  for (const name of [
    ".git",
    ".next",
    "node_modules",
    "dist",
    "build",
    "coverage",
    "vendor",
    "fixtures",
  ])
    it(`leaves out ${name}`, () => assert.equal(isOwnFolder(name), false));
});

describe("foldersUpFrom", () => {
  it("ends at the root", () => assert.deepEqual(foldersUpFrom("a/b"), ["a/b", "a", ""]));
  it("is only the root for the root", () => assert.deepEqual(foldersUpFrom(""), [""]));
});

describe("inOrder", () => {
  it("puts capitals first, in every locale", () =>
    assert.deepEqual(["b", "a", "B"].sort(inOrder), ["B", "a", "b"]));
});

describe("resolveImport", () => {
  const files = new Set([
    "index.ts",
    "src/pricing.ts",
    "src/tax/index.ts",
    "src/view.tsx",
    "src/old.js",
  ]);
  const from = "test/pricing_spec.ts";

  const cases: [string, string | undefined][] = [
    ["../src/pricing.ts", "src/pricing.ts"],
    ["../src/pricing", "src/pricing.ts"],
    ["../src/pricing.js", "src/pricing.ts"],
    ["../src/view.jsx", "src/view.tsx"],
    ["../src/old.js", "src/old.js"],
    ["../src/tax", "src/tax/index.ts"],
    ["../src/tax/", "src/tax/index.ts"],
    ["..", "index.ts"],
    ["../src/absent", undefined],
    ["../../outside", undefined],
    ["zod", undefined],
  ];
  for (const [specifier, file] of cases)
    it(`finds ${file ?? "nothing"} for ${specifier}`, () =>
      assert.equal(resolveImport(files, from, specifier), file));
});

describe("pathFrom", () => {
  it("joins paths, and writes the root as nothing", () => {
    assert.equal(pathFrom("a/b", "../c/"), "a/c");
    assert.equal(pathFrom("a", ".."), "");
    assert.equal(pathFrom("", "./a"), "a");
  });
});
