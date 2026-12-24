import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { fakeProject } from "./fake-repository.ts";
import { checkAudit } from "./gate-audit.ts";

const PACKAGE = '{"devDependencies":{"typescript":"7"}}';
const check = (command: string, files: Record<string, string> = {}) => {
  const gates = JSON.stringify({ gates: [{ command }] });
  const { tree, project } = fakeProject({
    ".hone-gates.json": gates,
    "package.json": PACKAGE,
    ...files,
  });
  return checkAudit(tree, project);
};

describe("checkAudit", () => {
  it("finds nothing wrong when npm audit stops a gate for a moderate finding", () => {
    for (const command of [
      "npm audit",
      "npm audit --audit-level=moderate",
      "npm audit --omit=dev --audit-level low",
    ]) {
      assert.equal(check(command).followed, null, command);
      assert.equal(check(command).to_judge, undefined);
    }
  });

  it("refutes gates that audit nothing, or let a moderate finding through", () => {
    for (const command of [
      "npm test",
      "npm audit --audit-level=high",
      "npm audit --audit-level=none",
      "npm audit || true",
      "npm audit signatures",
      "npm audit fix",
      "bun audit --audit-level=critical",
    ])
      assert.equal(check(command).followed, false, command);
  });

  it("asks a person about another audit, because the intent names npm audit", () => {
    for (const command of ["bun audit", "pnpm audit", "yarn npm audit", "osv-scanner scan ."]) {
      const verdict = check(command);
      assert.equal(verdict.followed, null, command);
      assert.deepEqual(verdict.to_judge?.[0]?.locations, [{ path: ".hone-gates.json", line: 1 }]);
    }
  });

  it("does not apply without dependencies", () =>
    assert.equal(check("x", { "package.json": '{"dependencies":{}}' }).applicable, false));
});
