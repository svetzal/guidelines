import { posix } from "node:path";
import { type Packages, packagesOf } from "./packages.ts";
import { importsOf } from "./source-text.ts";
import { browserTests, isSource, stemOf, type TestFile, testFiles } from "./test-files.ts";
import { folderOf, foldersUpFrom, resolveImport, type Tree } from "./tree.ts";
import {
  count,
  listed,
  notApplicable,
  type Place,
  refuted,
  unproven,
  type Verdict,
} from "./verdict.ts";

type Placement =
  | { readonly state: "beside"; readonly modules: readonly string[] }
  | { readonly state: "elsewhere"; readonly module: string }
  /** Modules elsewhere have the name, and nothing shows that the spec is of one of them. */
  | { readonly state: "doubtful"; readonly modules: readonly string[] }
  | { readonly state: "no module" };

type Placed<State extends Placement["state"]> = Extract<Placement, { state: State }> & Place;

type Facts = {
  readonly beside: number;
  readonly elsewhere: readonly Placed<"elsewhere">[];
  readonly doubtful: readonly Placed<"doubtful">[];
  readonly homeless: readonly Placed<"no module">[];
  /** The modules without a spec beside them. */
  readonly bare: readonly string[];
};

type Project = {
  readonly tree: Tree;
  readonly files: ReadonlySet<string>;
  readonly packages: Packages;
  /** The modules by folder and name, such as `src/pricing`. */
  readonly byStem: ReadonlyMap<string, readonly string[]>;
  /** The modules by name only, without those that help tests. */
  readonly byName: ReadonlyMap<string, readonly string[]>;
};

const COMPONENT = /\.(?:astro|svelte|vue)$/;
const CONFIG = /\.config\.\w+$/;
const ASSERTIONS =
  /^(?:(?:node:)?(?:assert|test)(?:\/.*)?|bun:test|vitest|chai|expect|@jest\/globals)$/;
const TEST_FOLDERS = new Set(["__tests__", "e2e", "spec", "specs", "test", "tests"]);

/**
 * craftsperson/typescript/colocate-tests-with-modules and
 * craftsperson/typescript/bun-cli/colocate-module-tests: the spec of a module is in the
 * folder of the module. How the spec is spelled is for the check on names.
 */
export function checkTestPlaces(tree: Tree): Verdict {
  const all = testFiles(tree);
  if (all.length === 0) return notApplicable({ test_files: 0 }, "there is no test file");
  const isBrowserTest = browserTests(tree);
  const tests = all.filter((test) => !isBrowserTest(test.path));
  const counts = { test_files: all.length, browser_tests: all.length - tests.length };
  if (tests.length === 0)
    return notApplicable(counts, "every test file is a browser test, which is of no one module");

  const facts = factsOf(tree, tests, modulesOf(tree, all));
  const signals = { ...counts, ...signalsOf(facts) };
  return facts.elsewhere.length > 0
    ? refuted(signals, faultEvidence(facts), facts.elsewhere)
    : verdictWithoutFault(signals, facts);
}

function factsOf(tree: Tree, tests: readonly TestFile[], modules: readonly string[]): Facts {
  const project = projectOf(tree, modules);
  const placed = tests.map((test) => ({ where: test.path, ...placeOf(project, test) }));
  const beside = placed.filter((one) => one.state === "beside");
  const covered = new Set(beside.flatMap((one) => one.modules));
  return {
    beside: beside.length,
    elsewhere: placed.filter((one) => one.state === "elsewhere"),
    doubtful: placed.filter((one) => one.state === "doubtful"),
    homeless: placed.filter((one) => one.state === "no module"),
    bare: modules.filter((path) => !isTestHelp(path) && !covered.has(path)),
  };
}

function signalsOf({ beside, elsewhere, doubtful, homeless, bare }: Facts) {
  return {
    specs_beside_their_module: beside,
    specs_away_from_their_module: elsewhere.map(({ where, module }) => ({ where, module })),
    specs_that_may_be_of_a_module_elsewhere: doubtful.map(({ where, modules }) => ({
      where,
      modules,
    })),
    specs_of_no_module: homeless.map(({ where }) => ({ where })),
    modules_without_a_spec_beside_them: bare.map((where) => ({ where })),
  };
}

function faultEvidence({ elsewhere, bare }: Facts): string[] {
  const pairs = elsewhere.map(({ where, module }) => `${where} (of ${module})`);
  const fault = `${count(elsewhere.length, "spec")} in another folder than the module: ${listed(pairs)}`;
  return [fault, ...bareNote(bare)];
}

function verdictWithoutFault(signals: Verdict["signals"], facts: Facts): Verdict {
  const questions = [
    { places: facts.doubtful, text: DOUBTFUL },
    { places: facts.homeless, text: HOMELESS },
  ].filter(({ places }) => places.length > 0);
  const asked = questions.map(
    ({ places, text }) =>
      `${count(places.length, "spec")}: ${listed(places.map((one) => one.where))}. ${text}`,
  );
  const found = `${count(facts.beside, "spec")} beside the module with the same name, and none in another folder than its module`;
  return unproven(signals, [found, ...asked, ...bareNote(facts.bare), LIMIT], questions);
}

const DOUBTFUL =
  "A module in another folder has the same name, and this check cannot show that the spec is of that one module. If it is, move the spec beside it.";
const HOMELESS =
  "No module has the same name. That is no fault in a spec of several modules or of a contract. Decide whether a reader finds it where it is.";
const LIMIT =
  "A check cannot tell which modules need a spec, or whether a spec covers the whole module.";

function bareNote(bare: readonly string[]): string[] {
  if (bare.length === 0) return [];
  return [
    `${count(bare.length, "module")} without a spec beside: ${listed(bare)}. That is no fault in itself: a file with only types, one that only exports others, and a thin gateway need none.`,
  ];
}

function modulesOf(tree: Tree, tests: readonly TestFile[]): string[] {
  const testPaths = new Set(tests.map((test) => test.path));
  return tree.files.filter(
    (path) =>
      (isSource(path) || COMPONENT.test(path)) && !CONFIG.test(path) && !testPaths.has(path),
  );
}

/** Whether a module is in a folder of tests, so that it is there to help them. */
const isTestHelp = (path: string): boolean =>
  folderOf(path)
    .split("/")
    .some((folder) => TEST_FOLDERS.has(folder));

function projectOf(tree: Tree, modules: readonly string[]): Project {
  return {
    tree,
    files: new Set(tree.files),
    packages: packagesOf(tree),
    byStem: Map.groupBy(modules, (path) => posix.join(folderOf(path), stemOf(path))),
    byName: Map.groupBy(
      modules.filter((path) => !isTestHelp(path)),
      stemOf,
    ),
  };
}

function placeOf(project: Project, test: TestFile): Placement {
  const names = namesOf(test.subject);
  const beside = names.map((name) => modulesBeside(project, folderOf(test.path), name));
  const near = beside.find((modules) => modules.length > 0);
  if (near !== undefined) return { state: "beside", modules: near };

  const own = project.packages.of(test.path);
  const away = names
    .map((name) => project.byName.get(name) ?? [])
    .map((modules) => modules.filter((path) => project.packages.of(path) === own))
    .find((modules) => modules.length > 0);
  if (away === undefined) return { state: "no module" };
  const [module, ...others] = away;
  // Every folder can have an index, so that name says nothing about which module it is.
  const isCertain =
    module !== undefined &&
    others.length === 0 &&
    stemOf(module) !== "index" &&
    !holdsAssertions(project.tree, module) &&
    loads(project, test.path, module, own?.name);
  return isCertain ? { state: "elsewhere", module } : { state: "doubtful", modules: away };
}

/** Such a module is a contract that tests share, and not what they test. */
const holdsAssertions = (tree: Tree, module: string): boolean =>
  importsOf(tree.read(module)).some(({ specifier }) => ASSERTIONS.test(specifier));

/** `gateway.integration` can be a spec of `gateway.integration.ts`, or of `gateway.ts`. */
function namesOf(subject: string): string[] {
  const shorter = subject.replace(/\.[^.]+$/, "");
  return shorter === subject ? [subject] : [subject, ...namesOf(shorter)];
}

/** The modules in this folder with this name. A folder with an index is a module too. */
function modulesBeside(project: Project, folder: string, name: string): readonly string[] {
  const stems = [posix.join(folder, name), posix.join(folder, name, "index")];
  if (posix.basename(folder) === name) stems.push(posix.join(folder, "index"));
  return stems.flatMap((stem) => project.byStem.get(stem) ?? []);
}

/**
 * Whether a spec loads this module: itself, through an alias that ends in its name, or
 * through the package or an index above it.
 */
function loads(
  project: Project,
  spec: string,
  module: string,
  packageName: string | undefined,
): boolean {
  const above = new Set(foldersUpFrom(folderOf(module)));
  return importsOf(project.tree.read(spec)).some(({ specifier }) => {
    const file = resolveImport(project.files, spec, specifier);
    if (file !== undefined)
      return file === module || (stemOf(file) === "index" && above.has(folderOf(file)));
    if (specifier.startsWith(".")) return false;
    if (packageName !== undefined && `${specifier}/`.startsWith(`${packageName}/`)) return true;
    const last = posix.basename(specifier).replace(/\.\w+$/, "");
    return specifier.includes("/") && last === stemOf(module);
  });
}
