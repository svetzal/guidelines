import assert from "node:assert/strict";
import { it } from "node:test";
import { fakeTree } from "./fake-tree.ts";
import type { Tree } from "./tree.ts";
import type { Verdict } from "./verdict.ts";

type Check = (tree: Tree) => Verdict;

/** What a check says of one line of code: a fault, a question, neither, or that it does not apply. */
export type Outcome = "fault" | "question" | "nothing" | "not applicable";

export function outcomeOf(check: Check, files: Readonly<Record<string, string>>): Outcome {
  const verdict = check(fakeTree(files));
  if (!verdict.applicable) return "not applicable";
  if (verdict.followed === false) return "fault";
  return verdict.to_judge === undefined ? "nothing" : "question";
}

/** One spec for each piece of code, in a file with this path. */
export function cases(
  check: Check,
  path: string,
  outcome: Outcome,
  sources: readonly string[],
): void {
  for (const source of sources)
    it(`${outcome}: ${source.replace(/\s+/g, " ")}`, () =>
      assert.equal(outcomeOf(check, { [path]: source }), outcome));
}
