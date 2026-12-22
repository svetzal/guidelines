import { checkTestNames } from "./test-names.ts";
import { checkTestPlaces } from "./test-places.ts";
import type { Tree } from "./tree.ts";
import type { Verdict } from "./verdict.ts";

/** One run of a check: its arguments, its settings and the document that it prints. */

/** A reason why there is no verdict, in one plain sentence. */
export class Refusal extends Error {
  override readonly name = "Refusal";
}

export type Request = {
  readonly check: (tree: Tree) => Verdict;
  readonly workspace: string;
  readonly config: string | undefined;
};

const CHECKS: ReadonlyMap<string, (tree: Tree) => Verdict> = new Map([
  ["name-tests-as-specifications", checkTestNames],
  ["colocate-tests-with-modules", checkTestPlaces],
]);

/** Reads `<check> --workspace <folder> [--config <file>]`. */
export function parseRequest(words: readonly string[]): Request {
  const [name = "", ...rest] = words;
  const check = CHECKS.get(name);
  if (check === undefined)
    throw new Refusal(`There is no TypeScript check with the name "${name}".`);
  const options = new Map<string, string>();
  for (let at = 0; at < rest.length; at += 2) {
    const [option = "", value] = rest.slice(at, at + 2);
    if ((option !== "--workspace" && option !== "--config") || value === undefined)
      throw new Refusal(
        `Use this check with --workspace <folder> --config <file>, not "${rest.join(" ")}".`,
      );
    options.set(option, value);
  }
  const workspace = options.get("--workspace");
  if (workspace === undefined) throw new Refusal("This check needs --workspace <folder>.");
  return { check, workspace, config: options.get("--config") };
}

/** Neither check has a setting, but a file that is no JSON object is a mistake to report. */
export function validateConfig(path: string, text: string): void {
  let config: unknown;
  try {
    config = JSON.parse(text);
  } catch {
    throw new Refusal(`--config ${path} is not JSON.`);
  }
  if (typeof config !== "object" || config === null || Array.isArray(config))
    throw new Refusal(`--config ${path} must hold a JSON object.`);
}

export const documentOf = (verdict: Verdict): string => `${JSON.stringify(verdict)}\n`;
