import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { fakeProject } from "./fake-repository.ts";
import { checkTypes } from "./gate-types.ts";

const check = (command: string, files: Record<string, string> = {}) => {
  const gates = JSON.stringify({ gates: [{ command }] });
  const { tree, project } = fakeProject({ ".hone-gates.json": gates, "a.ts": "", ...files });
  return checkTypes(tree, project);
};

describe("checkTypes", () => {
  it("finds nothing wrong when a gate runs the compiler", () => {
    for (const command of [
      "bunx tsc --noEmit",
      "tsc -p tsconfig.json",
      "npx -p typescript tsc",
      "tsgo --noEmit",
    ])
      assert.equal(check(command).followed, null, command);
  });

  it("refutes gates that do not, or that leave the types out", () => {
    for (const command of [
      "bun build a.ts",
      "tsc --version",
      "tsc --noCheck",
      "tsc --noEmit || true",
      "tsc -p other",
    ])
      assert.equal(check(command).followed, false, command);
  });

  it("applies to JavaScript that the compiler looks at, and to no other", () => {
    const { tree, project } = fakeProject({ "a.js": "" });
    assert.equal(checkTypes(tree, project).applicable, false);
    const checked = fakeProject({ "a.js": "", "tsconfig.json": "{}" });
    assert.equal(checkTypes(checked.tree, checked.project).followed, false);
  });

  it("refutes a hidden error without a reason", () => {
    const verdict = check("tsc", { "a.ts": "// @ts-ignore\nb;" });
    assert.deepEqual([verdict.followed, verdict.locations], [false, [{ path: "a.ts", line: 1 }]]);
  });
});
