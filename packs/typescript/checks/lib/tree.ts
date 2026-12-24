import { posix } from "node:path";

/** The files of a project. Paths are relative to its folder, with `/`, and sorted. */
export type Tree = {
  readonly files: readonly string[];
  readonly read: (path: string) => string;
};

// Installed, copied, built or written to test with, so not the code of the project. The
// first eight are the ones that Alloy leaves out when it looks for ecosystems.
const NOT_ITS_OWN = new Set([
  "node_modules",
  "vendor",
  "third_party",
  "deps",
  "target",
  "_build",
  "fixtures",
  "testdata",
  "dist",
  "build",
  "coverage",
  "__fixtures__",
  "__mocks__",
  "__snapshots__",
]);

export const isHidden = (name: string): boolean => name.startsWith(".");

/** Whether the folder with this name can hold code of the project. */
export const isOwnFolder = (name: string): boolean => !isHidden(name) && !NOT_ITS_OWN.has(name);

/** The folder that a file or a folder is in, which is "" for the root. */
export function folderOf(path: string): string {
  const folder = posix.dirname(path);
  return folder === "." ? "" : folder;
}

/** A path from a folder. Both are from the same root, which is "". */
export function pathFrom(folder: string, path: string): string {
  const joined = posix.join(folder, path).replace(/\/$/, "");
  return joined === "." ? "" : joined;
}

/** The folders from this one up to the root, both included. */
export function foldersUpFrom(folder: string): string[] {
  return folder === "" ? [""] : [folder, ...foldersUpFrom(folderOf(folder))];
}

/** Order by code unit, which no locale changes. */
export const inOrder = (one: string, other: string): number =>
  one < other ? -1 : one > other ? 1 : 0;

const EXTENSIONS = [".ts", ".tsx", ".mts", ".cts", ".js", ".jsx", ".mjs", ".cjs", ".json"];

/**
 * The file that an import with a relative path loads, or undefined when it is not among
 * the files. An import can name `./pricing.js` when the file is `pricing.ts`.
 */
export function resolveImport(
  files: ReadonlySet<string>,
  from: string,
  specifier: string,
): string | undefined {
  if (!/^\.\.?(?:\/|$)/.test(specifier)) return undefined;
  const joined = posix.join(folderOf(from), specifier).replace(/\/$/, "");
  const path = joined === "." ? "" : joined;
  const bare = path.replace(/\.[cm]?jsx?$/, "");
  const inside = path === "" ? "index" : `${path}/index`;
  return [
    path,
    ...EXTENSIONS.map((extension) => path + extension),
    ...EXTENSIONS.map((extension) => bare + extension),
    ...EXTENSIONS.map((extension) => inside + extension),
  ].find((candidate) => files.has(candidate));
}
