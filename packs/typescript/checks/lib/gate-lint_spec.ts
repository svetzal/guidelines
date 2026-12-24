import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { fakeProject } from "./fake-repository.ts";
import { checkFormatting, checkLintAndFormat, checkLintWarnings } from "./gate-lint.ts";

type Check = typeof checkFormatting;

const verdictOf = (check: Check, command: string, files: Record<string, string> = {}) => {
  const gates = JSON.stringify({ gates: [{ command }] });
  const { tree, project } = fakeProject({
    ".hone-gates.json": gates,
    "a.ts": "",
    "package.json": "{}",
    ...files,
  });
  return check(tree, project);
};
const followed = (check: Check, command: string, files?: Record<string, string>) =>
  verdictOf(check, command, files).followed;

describe("checkFormatting", () => {
  it("finds nothing wrong when a gate checks the formatting with Biome", () => {
    for (const command of [
      "biome check",
      "biome ci .",
      "bunx biome format src",
      "npx @biomejs/biome check",
    ])
      assert.equal(followed(checkFormatting, command, { "src/b.ts": "" }), null, command);
  });

  it("refutes gates that do not check it", () => {
    for (const command of [
      "biome lint",
      "biome check --write",
      "biome format --fix .",
      "biome check --formatter-enabled=false",
      "biome check docs",
      "echo biome check",
      "# biome check",
      "biome check || true",
      "tsc",
    ])
      assert.equal(followed(checkFormatting, command), false, command);
  });

  it("takes a rewrite for a check when the gate then looks for changes", () =>
    assert.equal(followed(checkFormatting, "biome format --write && git diff --exit-code"), null));

  it("refutes a formatter that is switched off in the settings", () => {
    const files = { "biome.jsonc": '{ "formatter": { "enabled": false }, } // off' };
    assert.equal(followed(checkFormatting, "biome check", files), false);
  });

  it("refutes another formatter, and names it", () => {
    const { followed: held, evidence } = verdictOf(checkFormatting, "prettier --check .");
    assert.equal(held, false);
    assert.match(evidence.join(), /prettier/);
  });

  it("does not apply without code", () => {
    const { tree, project } = fakeProject({ "a.d.ts": "" });
    assert.equal(checkFormatting(tree, project).applicable, false);
  });
});

describe("checkLintWarnings", () => {
  it("finds nothing wrong when a warning stops a gate", () => {
    for (const command of [
      "biome lint --error-on-warnings",
      "biome check --error-on-warnings --write .",
    ])
      assert.equal(followed(checkLintWarnings, command), null, command);
  });

  it("refutes a linter that lets a warning through", () => {
    for (const command of [
      "biome check",
      "biome format --error-on-warnings",
      "biome lint --error-on-warnings --diagnostic-level=error",
      "biome check --error-on-warnings --linter-enabled=false",
      "eslint --max-warnings 0",
    ])
      assert.equal(followed(checkLintWarnings, command), false, command);
    assert.match(
      verdictOf(checkLintWarnings, "biome check").evidence.join(),
      /--error-on-warnings/,
    );
  });
});

describe("checkLintAndFormat", () => {
  it("wants both, in one command or in two", () => {
    assert.equal(followed(checkLintAndFormat, "biome check --error-on-warnings"), null);
    assert.equal(
      followed(checkLintAndFormat, "biome lint --error-on-warnings && biome format"),
      null,
    );
    assert.equal(followed(checkLintAndFormat, "biome lint --error-on-warnings"), false);
    assert.equal(followed(checkLintAndFormat, "biome check"), false);
  });

  it("refutes a comment that switches off every rule", () => {
    const verdict = verdictOf(checkLintAndFormat, "biome check --error-on-warnings", {
      "a.ts": "\n// biome-ignore lint: noise",
    });
    assert.deepEqual([verdict.followed, verdict.locations], [false, [{ path: "a.ts", line: 2 }]]);
  });
});
