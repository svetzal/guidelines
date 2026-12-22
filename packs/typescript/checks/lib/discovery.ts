import { posix } from "node:path";
import { type Package, type Packages, packagesOf, runnersOf, runs } from "./packages.ts";
import { matches, type Pattern } from "./patterns.ts";
import { DEFAULTS, readSettings, type SettingsRunner } from "./runner-settings.ts";
import { browserTests } from "./test-files.ts";
import { resolveImport, type Tree } from "./tree.ts";

/** Whether the test runners of a project find its specs. */

export type Finding =
  | { readonly spec: string; readonly state: "found" }
  /** No package.json shows what runs the spec. */
  | { readonly spec: string; readonly state: "no runner known" }
  /** The settings have a part that a check does not run or read. */
  | { readonly spec: string; readonly state: "unknown"; readonly runner: string }
  | {
      readonly spec: string;
      readonly state: "missed";
      readonly runner: string;
      /** The file to change. */
      readonly settings: string;
    };

type Search = {
  readonly patterns: readonly Pattern[];
  readonly complete: boolean;
  /** The files with settings, the nearest first. */
  readonly files: readonly string[];
};

const CONFIG =
  /^(?:[\w-]+\.)*(jest|vitest|vite|playwright)[.-](?:[\w-]+[.-])*(?:config|preset|projects|workspace)(?:\.[\w-]+)*\.(?:[cm]?[jt]s|json)$/;

export function discover(tree: Tree, specs: readonly string[]): Finding[] {
  const packages = packagesOf(tree);
  const isBrowserTest = browserTests(tree);
  const searches = new Map<string, Search>();
  const searchOf = (runner: SettingsRunner, own: Package): Search => {
    const key = `${runner} ${own.path}`;
    const search = searches.get(key) ?? searchFor(tree, packages, runner, own);
    searches.set(key, search);
    return search;
  };
  return specs.map((spec) => {
    const own = packages.of(spec);
    const runners = own ? runnersOf(own, isBrowserTest(spec)) : [];
    if (own === undefined || runners.length === 0) return { spec, state: "no runner known" };
    const settable = runners.filter((runner) => runner !== "other");
    if (settable.length < runners.length) return { spec, state: "found" };
    const all = settable.map((runner) => searchOf(runner, own));
    return finding(spec, settable.join(" or "), all, own);
  });
}

function finding(spec: string, runner: string, all: readonly Search[], own: Package): Finding {
  if (all.some(({ patterns }) => patterns.some((pattern) => matches(pattern, spec))))
    return { spec, state: "found" };
  if (!all.every((search) => search.complete)) return { spec, state: "unknown", runner };
  const settings = all.flatMap((search) => search.files)[0] ?? own.path;
  return { spec, state: "missed", runner, settings };
}

/** Whether a file has settings of this runner. Vitest also reads those of Vite. */
export function isConfigOf(runner: SettingsRunner, path: string): boolean {
  const owner = CONFIG.exec(posix.basename(path))?.[1];
  return owner === runner || (runner === "vitest" && owner === "vite");
}

/**
 * All that the settings of a runner look for, in a package and in those above it. A
 * package can have several files with settings, and any one of them can find a spec.
 */
function searchFor(tree: Tree, packages: Packages, runner: SettingsRunner, own: Package): Search {
  const chain = packages.above(own.path);
  const scripts = scriptSettings(tree, chain, runner);
  const configs = chain.flatMap((one) =>
    tree.files.filter((path) => isConfigOf(runner, path) && packages.of(path) === one),
  );
  const files = [...new Set([...scripts.files, ...configs])];
  const inPackages = chain.flatMap(({ path, jest }) =>
    runner === "jest" && jest !== undefined ? [{ path, text: jest }] : [],
  );
  const read = readAll(tree, files, inPackages);
  const patterns = [...scripts.patterns, ...read.patterns];
  return {
    patterns: patterns.length > 0 ? patterns : DEFAULTS[runner],
    complete: scripts.complete && read.complete,
    files: [...files, ...inPackages.map((one) => one.path)],
  };
}

const ANY_SPEC: Pattern = { kind: "glob", text: "**/*_spec.*" };

/** What the scripts that start a runner tell it: `--config <file>`, or a name of tests. */
function scriptSettings(tree: Tree, chain: readonly Package[], runner: SettingsRunner): Search {
  const known = new Set(tree.files);
  const started = chain.flatMap((one) =>
    one.scripts.filter((script) => runs(script, runner)).map((script) => ({ one, script })),
  );
  const named = started.flatMap(({ one, script }) =>
    [...script.matchAll(/\s(?:--config|-c)[\s=]+["']?([^\s"'{]+)/g)].map((match) =>
      posix.join(one.folder, match[1] ?? ""),
    ),
  );
  return {
    patterns: started.some(({ script }) => script.includes("_spec")) ? [ANY_SPEC] : [],
    complete: named.every((path) => known.has(path)),
    files: named.filter((path) => known.has(path)),
  };
}

/** Reads settings, and those that they take in from other files of the project. */
function readAll(
  tree: Tree,
  files: readonly string[],
  inPackages: readonly { readonly path: string; readonly text: string }[],
): { patterns: Pattern[]; complete: boolean } {
  const known = new Set(tree.files);
  const queue = [...inPackages, ...files.map((path) => ({ path, text: tree.read(path) }))];
  const seen = new Set(files);
  const patterns: Pattern[] = [];
  let complete = true;
  for (const { path, text } of queue) {
    const settings = readSettings(text);
    patterns.push(...settings.patterns);
    complete &&= settings.complete;
    for (const name of settings.more.filter((one) => !one.includes("*"))) {
      const file = resolveImport(known, path, name);
      complete &&= file !== undefined;
      if (file === undefined || seen.has(file)) continue;
      seen.add(file);
      queue.push({ path: file, text: tree.read(file) });
    }
  }
  return { patterns, complete };
}
