import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { fakeTree } from "./fake-tree.ts";
import { blanketLintSuppressions, undocumentedTypeSuppressions } from "./suppressions.ts";

const lines = (find: typeof blanketLintSuppressions, text: string): (number | undefined)[] =>
  find(fakeTree({ "a.ts": text })).map(({ line }) => line);

describe("blanketLintSuppressions", () => {
  it("finds a biome-ignore that names no rule, or a group of them", () =>
    assert.deepEqual(
      lines(
        blanketLintSuppressions,
        [
          "// biome-ignore lint/suspicious/noExplicitAny: a reason",
          "// biome-ignore lint: a reason",
          "/* biome-ignore lint/suspicious: a reason */",
          "// biome-ignore-all lint: a reason",
          "// biome-ignore format: a table",
          "// biome-ignore assist/source/organizeImports: a reason",
          "// biome-ignore lint/plugin/noMocks: a reason",
          'const text = "// biome-ignore lint: a reason";',
        ].join("\n"),
      ),
      [2, 3, 4],
    ));
});

describe("undocumentedTypeSuppressions", () => {
  it("finds one without a reason, on its line or just above it", () =>
    assert.deepEqual(
      lines(
        undocumentedTypeSuppressions,
        [
          "// @ts-expect-error the types of the package lag behind",
          "a;",
          "// @ts-ignore",
          "b;",
          "// The types of the package lag behind.",
          "// @ts-ignore",
          "c;",
          "/* @ts-expect-error TS2322 */",
          "d;",
          "// About e.",
          "",
          "// @ts-nocheck",
          "// Do not use @ts-ignore here.",
        ].join("\n"),
      ),
      [3, 8, 12],
    ));
});
