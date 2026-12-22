import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { fakeTree } from "./fake-tree.ts";
import { browserTests, holdsTest, isSource, testFiles } from "./test-files.ts";

const paths = (files: Record<string, string>): string[] =>
  testFiles(fakeTree(files)).map((test) => test.path);

describe("isSource", () => {
  for (const name of [
    "a.ts",
    "a.tsx",
    "a.mts",
    "a.cts",
    "a.js",
    "a.jsx",
    "a.mjs",
    "a.cjs",
    "cmd.ts",
  ])
    it(`takes ${name}`, () => assert.equal(isSource(name), true));
  for (const name of ["a.d.ts", "a.d.mts", "a.d.css.ts", "a.json", "a.test.ts.snap", "a.vue"])
    it(`leaves out ${name}`, () => assert.equal(isSource(name), false));
});

describe("testFiles", () => {
  it("takes the four ways to name a test, in every extension", () =>
    assert.deepEqual(
      testFiles(
        fakeTree({ "a.test.ts": "", "b.spec.jsx": "", "c_test.mjs": "", "d_spec.cts": "" }),
      ).map(({ subject, asSpec }) => [subject, asSpec]),
      [
        ["a", "a_spec.ts"],
        ["b", "b_spec.jsx"],
        ["c", "c_spec.mjs"],
        ["d", "d_spec.cts"],
      ],
    ));

  it("keeps the folder and the other parts of a name", () =>
    assert.equal(
      testFiles(fakeTree({ "src/git.integration.test.ts": "" }))[0]?.asSpec,
      "src/git.integration_spec.ts",
    ));

  it("leaves out names that only look like one", () =>
    assert.deepEqual(
      paths({ "latest.ts": "", "test.ts": "", "spec-reader.ts": "", "tsconfig.test.json": "" }),
      [],
    ));

  it("takes a file in __tests__ only when it holds a test", () =>
    assert.deepEqual(
      paths({
        "src/__tests__/pricing.ts": 'describe("pricing", () => {});',
        "src/__tests__/helpers.ts": "export const rates = [];",
        "src/helpers.ts": 'describe("not in a test folder", () => {});',
      }),
      ["src/__tests__/pricing.ts"],
    ));
});

describe("holdsTest", () => {
  for (const source of [
    'test("a", f);',
    "\nit.each([1])('a', f);",
    "describe.skip('a', f)",
    "await test('a', f)",
  ])
    it(`finds the test in ${JSON.stringify(source)}`, () => assert.equal(holdsTest(source), true));
  for (const source of [
    "export function shared() {\n  describe('a', f);\n}",
    "// test('a')",
    "`\ntest(1)`",
    "testing(1)",
  ])
    it(`finds none in ${JSON.stringify(source)}`, () => assert.equal(holdsTest(source), false));
});

describe("browserTests", () => {
  const isBrowserTest = (files: Record<string, string>): boolean =>
    browserTests(fakeTree(files))("a_spec.ts");

  it("knows a test that imports Playwright", () =>
    assert.equal(
      isBrowserTest({ "a_spec.ts": 'import { expect, test } from "@playwright/test";' }),
      true,
    ));

  it("knows one that gets its test from a helper, however far", () =>
    assert.equal(
      isBrowserTest({
        "a_spec.ts": 'import { test } from "./fixtures";',
        "fixtures.ts": 'import { test as base } from "./base";',
        "base.ts": 'export { test } from "@playwright/test";',
      }),
      true,
    ));

  it("does not count a type of Playwright", () => {
    assert.equal(
      isBrowserTest({ "a_spec.ts": 'import type { Page } from "@playwright/test";' }),
      false,
    );
    assert.equal(
      isBrowserTest({ "a_spec.ts": 'import { type Page } from "@playwright/test";' }),
      false,
    );
  });

  it("does not count a helper that gives something else than a test", () =>
    assert.equal(
      isBrowserTest({
        "a_spec.ts": 'import { test } from "vitest";\nimport { open } from "./page";',
        "page.ts": 'import { chromium } from "@playwright/test";',
      }),
      false,
    ));

  it("comes to an end with helpers that import each other", () =>
    assert.equal(
      isBrowserTest({
        "a_spec.ts": 'import { test } from "./b";',
        "b.ts": 'import { test } from "./c";',
        "c.ts": 'import { test } from "./b";',
      }),
      false,
    ));
});
