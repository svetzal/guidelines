import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { fakeTree } from "./fake-tree.ts";
import { checkTestPlaces } from "./test-places.ts";

const check = (files: Record<string, string>) => checkTestPlaces(fakeTree(files));

describe("checkTestPlaces", () => {
  it("does not apply without tests, or with only browser tests", () => {
    assert.equal(check({ "src/a.ts": "" }).applicable, false);
    const browser = 'import { test } from "@playwright/test";';
    assert.equal(check({ "src/login.ts": "", "e2e/login_spec.ts": browser }).applicable, false);
  });

  const beside: [string, string][] = [
    ["src/a.ts", "src/a_spec.ts"],
    ["src/a.ts", "src/a.test.ts"],
    ["src/a.tsx", "src/a_spec.ts"],
    ["src/a.vue", "src/a_spec.ts"],
    ["src/a.ts", "src/a.integration_spec.ts"],
    ["src/a.service.ts", "src/a.service_spec.ts"],
    ["src/a/index.ts", "src/a/a_spec.ts"],
    ["src/a/index.ts", "src/a_spec.ts"],
  ];
  for (const [module, spec] of beside)
    it(`takes ${spec} for the spec of ${module}`, () => {
      const { followed, signals } = check({ [module]: "", [spec]: "" });
      assert.equal(followed, null);
      assert.equal(signals["specs_beside_their_module"], 1);
      assert.deepEqual(signals["modules_without_a_spec_beside_them"], []);
    });

  const imports: [string, string][] = [
    ["the module", "../src/a"],
    ["an index above it", "../src"],
    ["an alias", "@/a"],
    ["the package", "shop"],
  ];
  const project = { "package.json": '{"name":"shop"}', "src/a.ts": "", "src/index.ts": "" };
  for (const [what, specifier] of imports)
    it(`refutes a spec in another folder that loads ${what}`, () => {
      const verdict = check({ ...project, "test/a_spec.ts": `import { a } from "${specifier}";` });
      assert.equal(verdict.followed, false);
      assert.deepEqual(verdict.locations, [{ path: "test/a_spec.ts" }]);
    });

  it("refutes a spec in __tests__", () =>
    assert.equal(
      check({ "src/a.ts": "", "src/__tests__/a.ts": 'import { a } from "../a";\ntest("a", f);' })
        .followed,
      false,
    ));

  const doubtful: [string, Record<string, string>][] = [
    ["that does not load the module", { "src/a.ts": "", "test/a_spec.ts": 'import a from "a";' }],
    [
      "when two modules have the name",
      { "src/a.ts": "", "lib/a.ts": "", "test/a_spec.ts": 'import "../src/a";' },
    ],
    ["of an index", { "src/index.ts": "", "test/index_spec.ts": 'import "../src/index";' }],
    [
      "that shares a contract",
      {
        "scripts/a.cjs": 'const assert = require("node:assert");',
        "src/a_spec.ts": 'import "../scripts/a.cjs";',
      },
    ],
  ];
  for (const [what, files] of doubtful)
    it(`leaves a spec ${what} to a person`, () => {
      const verdict = check(files);
      assert.equal(verdict.followed, null);
      assert.match(
        verdict.to_judge?.[0]?.text ?? "",
        /^A module in another folder has the same name/,
      );
    });

  const homeless: [string, Record<string, string>][] = [
    [
      "without a module of its name",
      { "src/a.ts": "", "test/conformance_spec.ts": 'import "../src/a";' },
    ],
    [
      "with only a page object of its name",
      { "test/pages/a.ts": "", "test/a_spec.ts": 'import "./pages/a";' },
    ],
    [
      "with only a declaration of its name",
      { "src/a.d.ts": "", "test/a_spec.ts": 'import "../src/a";' },
    ],
    [
      "with a module of its name in another package",
      {
        "a/package.json": "{}",
        "a/a.ts": "",
        "b/package.json": "{}",
        "b/a_spec.ts": 'import "../a/a";',
      },
    ],
  ];
  for (const [what, files] of homeless)
    it(`leaves a spec ${what} to a person`, () => {
      const verdict = check(files);
      assert.equal(verdict.followed, null);
      assert.match(verdict.to_judge?.[0]?.text ?? "", /^No module has the same name/);
    });

  it("mentions modules without a spec, but not settings and helpers of tests", () => {
    const { followed, signals } = check({
      "a.ts": "",
      "a_spec.ts": "",
      "types.ts": "",
      "vite.config.ts": "",
      "test/helpers.ts": "",
    });
    assert.equal(followed, null);
    assert.deepEqual(signals["modules_without_a_spec_beside_them"], [{ where: "types.ts" }]);
  });
});
