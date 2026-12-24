import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { checkBunCapabilities } from "./bun-capabilities.ts";
import { fakeTree } from "./fake-tree.ts";

const verdictOf = (fields: Record<string, unknown>, files: Record<string, string> = {}) =>
  checkBunCapabilities(fakeTree({ "package.json": JSON.stringify(fields), ...files }));
const depends = (...names: string[]) => ({
  dependencies: Object.fromEntries(names.map((name) => [name, "1"])),
});

describe("checkBunCapabilities", () => {
  it("does not apply without dependencies and tests", () =>
    assert.equal(verdictOf({ devDependencies: { typescript: "7" } }).applicable, false));

  it("finds nothing wrong with tests for the runner of Bun", () => {
    const verdict = verdictOf({}, { "a_spec.ts": 'import { expect } from "bun:test";' });
    assert.deepEqual([verdict.followed, verdict.to_judge], [null, undefined]);
  });

  it("refutes a package that does only what Bun does", () => {
    const verdict = verdictOf(depends("node-fetch"));
    assert.deepEqual([verdict.followed, verdict.locations], [false, [{ path: "package.json" }]]);
    assert.match(verdict.evidence.join(), /node-fetch \(`fetch`\)/);
    assert.equal(
      verdictOf({ devDependencies: { "node-fetch": "3" } }, { "a_spec.ts": "" }).followed,
      null,
    );
  });

  it("refutes tests for another runner, or with other assertions", () => {
    for (const name of ["vitest", "@jest/globals", "chai", "vitest/config"]) {
      const verdict = verdictOf({}, { "a_spec.ts": `import { expect } from "${name}";` });
      assert.deepEqual(
        [verdict.followed, verdict.locations],
        [false, [{ path: "a_spec.ts" }]],
        name,
      );
    }
    const jest = verdictOf({ scripts: { test: "jest" } }, { "a_spec.ts": "test();" });
    assert.deepEqual(jest.locations, [{ path: "package.json" }]);
  });

  it("leaves browser tests to Playwright", () => {
    const browser = { "a_spec.ts": 'import { test } from "@playwright/test";' };
    assert.equal(verdictOf({}, browser).applicable, false);
    assert.equal(
      verdictOf({ scripts: { test: "bun test" } }, { ...browser, "b_spec.ts": "" }).followed,
      null,
    );
  });

  it("asks a person about a package that Bun covers in part, and about the others", () => {
    const { followed, to_judge, evidence } = verdictOf(depends("commander", "glob"));
    assert.equal(followed, null);
    assert.equal(to_judge?.length, 2);
    assert.match(evidence.join("\n"), /glob \(`Bun\.Glob`\)/);
    assert.match(evidence.join("\n"), /commander/);
  });

  it("asks a person about tests for Node.js", () => {
    const { followed, to_judge } = verdictOf(
      {},
      { "a_spec.ts": 'import { it } from "node:test";' },
    );
    assert.deepEqual([followed, to_judge?.[0]?.locations], [null, [{ path: "a_spec.ts" }]]);
  });

  it("asks a person when a document names the package together with Bun", () => {
    const note =
      "# Notes\n\nWe use `vitest` and not\nbun test, for its browser mode.\n\nRun node-fetch.\n";
    const spec = { "a_spec.ts": 'import { it } from "vitest";' };
    assert.equal(verdictOf({}, { ...spec, "docs/tests.md": note }).followed, null);
    assert.equal(verdictOf(depends("node-fetch"), { "docs/tests.md": note }).followed, false);
    assert.equal(verdictOf({}, { ...spec, "CHANGELOG.md": note }).followed, false);
  });
});
