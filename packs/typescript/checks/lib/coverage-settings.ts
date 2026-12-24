import { isConfigOf } from "./discovery.ts";
import { packagesOf } from "./packages.ts";
import { readSettings } from "./runner-settings.ts";
import { pieces } from "./source-text.ts";
import { resolveImport, type Tree } from "./tree.ts";

/** What the settings of a test runner say about coverage. */
export type Coverage = {
  /** Whether it measures coverage without being asked to. */
  readonly measures: boolean;
  /** Whether a run fails below a threshold. */
  readonly compares: "yes" | "no" | "unknown";
};

type Keys = { readonly measures: RegExp; readonly compares: RegExp };

const KEYS: Readonly<Record<"jest" | "vitest", Keys>> = {
  jest: { measures: /\bcollectCoverage\W+true\b/, compares: /\bcoverageThreshold\b/ },
  vitest: { measures: /\bcoverage\W+(?:[^{}]*\W)?enabled\W+true\b/, compares: /\bthresholds?\b/ },
};

export function coverageIn(tree: Tree, runner: "jest" | "vitest"): Coverage {
  const inPackages =
    runner === "jest" ? packagesOf(tree).all.flatMap(({ jest }) => jest ?? []) : [];
  const files = tree.files.filter((path) => isConfigOf(runner, path));
  const queue = [...files];
  const known = new Set(tree.files);
  const texts = [...inPackages];
  let isComplete = true;
  for (const path of queue) {
    const text = tree.read(path);
    texts.push(text);
    const { complete, more } = readSettings(text);
    isComplete &&= complete;
    for (const name of more) {
      const file = resolveImport(known, path, name);
      if (file === undefined) isComplete = false;
      else if (!queue.includes(file)) queue.push(file);
    }
  }
  const all = texts.map(withoutComments).join("\n");
  const compares = KEYS[runner].compares.test(all) ? "yes" : isComplete ? "no" : "unknown";
  return { measures: KEYS[runner].measures.test(all), compares };
}

const withoutComments = (text: string): string =>
  pieces(text)
    .map((piece) => piece.text)
    .join("");

/** Reads `bunfig.toml`, where bun has a table `test` for its test runner. */
export function readBunfig(text: string): Coverage {
  let table = "";
  let measures = false;
  let compares: Coverage["compares"] = "no";
  for (const line of text.split(/\r?\n/)) {
    const code = line.replace(/#.*$/, "").trim();
    table = /^\[\s*([\w.]+)\s*\]$/.exec(code)?.[1] ?? table;
    const key = table === "test" ? /^(\w+)\s*=/.exec(code)?.[1] : undefined;
    if (key === "coverage") measures = /=\s*true$/.test(code);
    if (key === "coverageThreshold" || table === "test.coverageThreshold") compares = "yes";
  }
  return { measures, compares };
}
