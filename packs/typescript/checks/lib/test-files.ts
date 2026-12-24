import { posix } from "node:path";
import { codeOnly, type Import, importsOf } from "./source-text.ts";
import { folderOf, resolveImport, type Tree } from "./tree.ts";

/** Which files are tests, and what their names say. */

export type TestFile = {
  readonly path: string;
  /** What the test is of, by its name: `pricing` for `src/pricing_spec.ts`. */
  readonly subject: string;
  /** The path with a name that ends in `_spec`. */
  readonly asSpec: string;
};

const SOURCE = /\.(?:[cm]?ts|tsx|[cm]?js|jsx)$/;
const DECLARATION = /\.d\.(?:[^.]+\.)?[cm]?ts$/;
const TEST_NAME = /^(.+)[._](?:test|spec)$/;
const TEST_FOLDER = "__tests__";
const TEST_FOLDERS = new Set([TEST_FOLDER, "e2e", "spec", "specs", "test", "tests"]);

// A call at the start of a line, so not one in a helper that other tests call.
const TOP_LEVEL_TEST = /^(?:(?:await|void)\s+)?(?:describe|it|suite|test)(?:\.\w+)*\s*[(<]/m;

/** Whether a file is TypeScript or JavaScript that runs, and not only a declaration. */
export const isSource = (path: string): boolean => SOURCE.test(path) && !DECLARATION.test(path);

/** Whether a file has only the settings of a tool. */
export const isConfig = (path: string): boolean => /\.config\.\w+$/.test(path);

/** Whether a module is in a folder of tests, so that it is there to help them. */
export const isTestHelp = (path: string): boolean =>
  folderOf(path)
    .split("/")
    .some((folder) => TEST_FOLDERS.has(folder));

export const isSpecName = (path: string): boolean => /._spec\.\w+$/.test(posix.basename(path));

/** The name of a file without its folder and its extension. */
export const stemOf = (path: string): string => posix.basename(path, posix.extname(path));

/**
 * The tests of a project: the files with the name of one, and those in a `__tests__`
 * folder that hold a test.
 */
export function testFiles(tree: Tree): TestFile[] {
  return tree.files.filter(isSource).flatMap((path) => {
    const named = TEST_NAME.exec(stemOf(path))?.[1];
    if (named !== undefined) return [testFile(path, named)];
    const isTest = path.split("/").includes(TEST_FOLDER) && holdsTest(tree.read(path), path);
    return isTest ? [testFile(path, stemOf(path))] : [];
  });
}

/** Whether running the file registers a test, so that it is more than a helper. */
export const holdsTest = (source: string, path = ""): boolean =>
  TOP_LEVEL_TEST.test(codeOnly(source, path));

/**
 * Whether a file is a browser test: it imports something that runs from Playwright, or
 * its `test` comes from a helper of the project that does.
 */
export function browserTests(tree: Tree): (path: string) => boolean {
  const files = new Set(tree.files);
  const known = new Map<string, boolean>();
  const usesPlaywright = (path: string): boolean => {
    const before = known.get(path);
    if (before !== undefined) return before;
    known.set(path, false); // so that files that import each other come to an end
    const uses =
      isSource(path) &&
      importsOf(tree.read(path), path).some((one) => {
        if (isPlaywright(one)) return true;
        const helper = /\btest\b/.test(one.clause) && resolveImport(files, path, one.specifier);
        return helper ? usesPlaywright(helper) : false;
      });
    known.set(path, uses);
    return uses;
  };
  return usesPlaywright;
}

function isPlaywright({ specifier, clause }: Import): boolean {
  if (specifier !== "@playwright/test" && specifier !== "playwright/test") return false;
  if (/^(?:import|export)\s+type\b/.test(clause)) return false;
  // `import { type Page }` loads nothing that runs.
  const names = /\{([^}]*)\}\s*from\s*$/.exec(clause)?.[1];
  const onlyNames = /^(?:import|export)\s*\{/.test(clause);
  return !onlyNames || (names ?? "").split(",").some((name) => /^\s*(?!type\s)\w/.test(name));
}

function testFile(path: string, subject: string): TestFile {
  const name = `${subject}_spec${posix.extname(path)}`;
  return { path, subject, asSpec: posix.join(posix.dirname(path), name) };
}
