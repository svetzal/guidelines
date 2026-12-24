import { isRecord, parseJson } from "./json.ts";
import type { SettingsRunner } from "./runner-settings.ts";
import { folderOf, foldersUpFrom, type Tree } from "./tree.ts";

/** What the `package.json` files of a project say about its tests. */

/** `other` stands for `bun test`, which finds `_spec`, and for runners that get a list. */
export type Runner = SettingsRunner | "other";

export type Package = {
  readonly folder: string;
  readonly path: string;
  readonly name: string | undefined;
  readonly scripts: readonly string[];
  readonly scriptsByName: ReadonlyMap<string, string>;
  /** What the package needs to run, without what only its development needs. */
  readonly runtimeDependencies: readonly string[];
  readonly dependencies: ReadonlySet<string>;
  /** The settings of Jest under the key `jest`, as JSON. */
  readonly jest: string | undefined;
  readonly readable: boolean;
};

export type Packages = {
  readonly all: readonly Package[];
  /** The package that a file belongs to: the nearest one above it. */
  readonly of: (path: string) => Package | undefined;
  /** That package and the ones above it, the nearest first. */
  readonly above: (path: string) => Package[];
};

const PACKAGE = /^(?:.*\/)?package\.json$/;

export function packagesOf(tree: Tree): Packages {
  const all = tree.files
    .filter((path) => PACKAGE.test(path))
    .map((path) => readPackage(path, tree.read(path)));
  const byFolder = new Map(all.map((one) => [one.folder, one]));
  const above = (path: string): Package[] =>
    foldersUpFrom(folderOf(path)).flatMap((folder) => byFolder.get(folder) ?? []);
  return { all, above, of: (path) => above(path)[0] };
}

export function readPackage(path: string, text: string): Package {
  const content = parseJson(text);
  const fields = isRecord(content) ? content : {};
  const inside = (key: string): Record<string, unknown> => {
    const value = fields[key];
    return isRecord(value) ? value : {};
  };
  const scriptsByName = new Map(
    Object.entries(inside("scripts")).filter(
      (entry): entry is [string, string] => typeof entry[1] === "string",
    ),
  );
  return {
    folder: folderOf(path),
    path,
    name: typeof fields["name"] === "string" ? fields["name"] : undefined,
    scripts: [...scriptsByName.values()],
    scriptsByName,
    runtimeDependencies: Object.keys(inside("dependencies")),
    dependencies: new Set(
      ["dependencies", "devDependencies", "peerDependencies", "optionalDependencies"].flatMap(
        (key) => Object.keys(inside(key)),
      ),
    ),
    jest: fields["jest"] === undefined ? undefined : JSON.stringify(fields["jest"]),
    readable: isRecord(content),
  };
}

/**
 * The runners that run a spec, as far as its package shows it. The scripts say more than
 * the dependencies, because a package that is no longer used can stay installed.
 */
export function runnersOf(one: Package, isBrowserTest: boolean): Runner[] {
  const playwright = hasPlaywright(one);
  if (isBrowserTest) return playwright ? ["playwright"] : [];
  const inScripts = (["jest", "vitest", "other"] as const).filter((runner) =>
    one.scripts.some((script) => runs(script, runner)),
  );
  if (inScripts.length > 0) return inScripts;
  const installed = (["jest", "vitest"] as const).filter((runner) => one.dependencies.has(runner));
  if (one.jest !== undefined && !installed.includes("jest")) return ["jest", ...installed];
  if (installed.length > 0) return installed;
  return playwright ? ["playwright"] : [];
}

/** Whether a script starts this runner. */
export function runs(script: string, runner: Runner): boolean {
  if (runner === "other")
    return /\bbun\s+(?:--?\S+\s+)*test\b|\bnode\s.*--test\b|\bdeno\s+test\b/.test(script);
  return script
    .split(/[\s;&|()"']+/)
    .some((word) =>
      new RegExp(
        `^(?:(?:.*/)?(?:\\.bin|node_modules/${runner}/.*)/)?${runner}(?:\\.[cm]?js|@\\S+)?$`,
      ).test(word),
    );
}

const hasPlaywright = (one: Package): boolean =>
  one.dependencies.has("@playwright/test") ||
  one.scripts.some((script) => runs(script, "playwright"));
