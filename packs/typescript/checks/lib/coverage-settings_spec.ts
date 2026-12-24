import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { coverageIn, readBunfig } from "./coverage-settings.ts";
import { fakeTree } from "./fake-tree.ts";

describe("readBunfig", () => {
  it("reads whether bun measures, and compares, from the part about tests", () => {
    const read = (text: string) => readBunfig(text);
    assert.deepEqual(read("[test]\ncoverage = true # yes\n"), { measures: true, compares: "no" });
    assert.deepEqual(read("[test]\ncoverageThreshold = 0.9"), { measures: false, compares: "yes" });
    assert.deepEqual(read("[test.coverageThreshold]\nlines = 0.9"), {
      measures: false,
      compares: "yes",
    });
    assert.deepEqual(read("[install]\ncoverage = true\n# coverageThreshold = 1"), {
      measures: false,
      compares: "no",
    });
  });
});

describe("coverageIn", () => {
  const read = (files: Record<string, string>, runner: "jest" | "vitest") =>
    coverageIn(fakeTree(files), runner);

  it("finds the threshold of Jest, in its settings or in package.json", () => {
    const yes = { measures: false, compares: "yes" };
    assert.deepEqual(
      read({ "jest.config.js": "x = { coverageThreshold: { global: { lines: 80 } } }" }, "jest"),
      yes,
    );
    assert.deepEqual(read({ "package.json": '{"jest":{"coverageThreshold":{}}}' }, "jest"), yes);
    assert.deepEqual(read({ "jest.config.ts": "x = { collectCoverage: true }" }, "jest"), {
      measures: true,
      compares: "no",
    });
  });

  it("finds the threshold of Vitest", () => {
    const text = "x = { test: { coverage: { enabled: true, thresholds: { lines: 80 } } } }";
    assert.deepEqual(read({ "vitest.config.ts": text }, "vitest"), {
      measures: true,
      compares: "yes",
    });
    assert.equal(read({ "vite.config.ts": "x = {} // thresholds: 1" }, "vitest").compares, "no");
  });

  it("follows settings to another file, and does not know what a package has", () => {
    const from = 'import base from "./base.js";';
    assert.equal(
      read({ "jest.config.js": from, "base.js": "x = { coverageThreshold }" }, "jest").compares,
      "yes",
    );
    assert.equal(read({ "jest.config.js": from, "base.js": "x = {}" }, "jest").compares, "no");
    assert.equal(read({ "jest.config.js": from }, "jest").compares, "unknown");
    assert.equal(
      read({ "jest.config.js": 'import x from "@shop/jest-preset";' }, "jest").compares,
      "unknown",
    );
  });
});
