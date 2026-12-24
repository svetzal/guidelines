import { type Package, packagesOf, runnersOf } from "./packages.ts";
import { importsOf } from "./source-text.ts";
import { browserTests, testFiles } from "./test-files.ts";
import type { Tree } from "./tree.ts";
import {
  count,
  listed,
  notApplicable,
  type Place,
  refuted,
  unproven,
  type Verdict,
} from "./verdict.ts";

/** Packages that do nothing that Bun does not do itself, and what does it there. */
const COVERED: ReadonlyMap<string, string> = new Map([
  ["cross-fetch", "`fetch`"],
  ["isomorphic-fetch", "`fetch`"],
  ["mkdirp", "`mkdir` with `recursive`"],
  ["node-fetch", "`fetch`"],
  ["rimraf", "`rm` with `recursive`"],
  ["string-width", "`Bun.stringWidth`"],
  ["strip-ansi", "`Bun.stripANSI`"],
  ["ts-node", "Bun runs TypeScript"],
  ["tsx", "Bun runs TypeScript"],
]);

/** Packages that Bun has something like, which can be enough. */
const PARTLY_COVERED: ReadonlyMap<string, string> = new Map([
  ["@iarna/toml", "`Bun.TOML`"],
  ["argon2", "`Bun.password`"],
  ["bcrypt", "`Bun.password`"],
  ["bcryptjs", "`Bun.password`"],
  ["better-sqlite3", "`bun:sqlite`"],
  ["cross-spawn", "`Bun.spawn`"],
  ["dotenv", "Bun reads `.env` files"],
  ["escape-html", "`Bun.escapeHTML`"],
  ["execa", "`Bun.spawn` and `Bun.$`"],
  ["fast-deep-equal", "`Bun.deepEquals`"],
  ["fast-glob", "`Bun.Glob`"],
  ["glob", "`Bun.Glob`"],
  ["globby", "`Bun.Glob`"],
  ["ioredis", "`Bun.redis`"],
  ["js-yaml", "`Bun.YAML`"],
  ["minimist", "`parseArgs` of `node:util`"],
  ["mysql2", "`Bun.SQL`"],
  ["pg", "`Bun.SQL`"],
  ["postgres", "`Bun.SQL`"],
  ["redis", "`Bun.redis`"],
  ["semver", "`Bun.semver`"],
  ["shelljs", "`Bun.$`"],
  ["smol-toml", "`Bun.TOML`"],
  ["sqlite3", "`bun:sqlite`"],
  ["toml", "`Bun.TOML`"],
  ["undici", "`fetch`"],
  ["uuid", "`crypto.randomUUID` and `Bun.randomUUIDv7`"],
  ["which", "`Bun.which`"],
  ["wrap-ansi", "`Bun.wrapAnsi`"],
  ["ws", "`WebSocket` and `Bun.serve`"],
  ["yaml", "`Bun.YAML`"],
  ["yargs-parser", "`parseArgs` of `node:util`"],
  ["zx", "`Bun.$`"],
]);

/** Test runners and assertions that take the place of those of Bun. */
const OTHER_TESTING =
  /^(vitest|@vitest\/expect|@jest\/globals|chai|mocha|ava|tap|uvu|jasmine|should|expect)(?:\/|$)/;

/** What Node.js has for tests. Bun can run it, and it is not the one of Bun. */
const OF_NODE = /^node:(?:test|assert)(?:\/|$)/;

type Use = Place & { readonly name: string; readonly instead?: string | undefined };

type Facts = {
  readonly dependencies: readonly Use[];
  readonly tests: number;
  /** The tests, and the package.json files, that use another runner or other assertions. */
  readonly testing: readonly Use[];
  readonly testsForNode: readonly Use[];
};

/**
 * craftsperson/typescript/bun-cli/reuse-bun-runtime-capabilities: a package that the
 * program needs does something that Bun does not, and the tests use the runner of Bun.
 */
export function checkBunCapabilities(tree: Tree): Verdict {
  const facts = factsOf(tree);
  const { dependencies, tests, testing } = facts;
  if (dependencies.length + tests === 0)
    return notApplicable(
      { dependencies: 0, tests: 0 },
      "the program needs no package, and there is no test",
    );
  const notes = paragraphsAboutBun(tree);
  const isNoted = ({ name }: Use): boolean => notes.some((note) => mentions(note, name));
  const covered = dependencies.filter(({ name }) => COVERED.has(name));
  const faults = [covered, testing].map((uses) => uses.filter((use) => !isNoted(use)));
  const [unneeded = [], foreign = []] = faults;
  const signals = signalsOf(facts);
  if (unneeded.length + foreign.length > 0)
    return refuted(
      signals,
      [...dependencyFault(unneeded), ...testingFault(foreign)],
      [...unneeded, ...foreign],
    );
  return withoutFault(signals, facts, [...covered, ...testing]);
}

function factsOf(tree: Tree): Facts {
  const { all } = packagesOf(tree);
  const isBrowserTest = browserTests(tree);
  const tests = testFiles(tree).filter(({ path }) => !isBrowserTest(path));
  const inTests = tests.flatMap(({ path }) => {
    const names = importsOf(tree.read(path), path).flatMap(
      ({ specifier }) => OTHER_TESTING.exec(specifier)?.[1] ?? [],
    );
    return [...new Set(names)].map((name) => ({ where: path, name }));
  });
  const inScripts = tests.length === 0 || inTests.length > 0 ? [] : all.flatMap(otherRunners);
  return {
    dependencies: all.flatMap(({ path, runtimeDependencies }) =>
      runtimeDependencies.map((name) => ({
        where: path,
        name,
        instead: COVERED.get(name) ?? PARTLY_COVERED.get(name),
      })),
    ),
    tests: tests.length,
    testing: [...inTests, ...inScripts],
    testsForNode: tests
      .filter(({ path }) =>
        importsOf(tree.read(path), path).some(({ specifier }) => OF_NODE.test(specifier)),
      )
      .map(({ path }) => ({ where: path, name: path })),
  };
}

function otherRunners(one: Package): Use[] {
  return runnersOf(one, false)
    .filter((runner) => runner === "jest" || runner === "vitest")
    .map((name) => ({ where: one.path, name }));
}

function signalsOf({ dependencies, tests, testing }: Facts): Verdict["signals"] {
  return {
    dependencies: dependencies.map(({ where, name, instead = null }) => ({
      where,
      name,
      bun_has: instead,
    })),
    tests,
    tests_with_other_tools: testing.map(({ where, name }) => ({ where, name })),
  };
}

const named = (uses: readonly Use[]): string =>
  listed(uses.map(({ name, instead }) => (instead === undefined ? name : `${name} (${instead})`)));

function dependencyFault(uses: readonly Use[]): string[] {
  if (uses.length === 0) return [];
  return [
    `${count(uses.length, "dependency").replace(/ys$/, "ies")} for what Bun does itself: ${named(uses)}`,
  ];
}

function testingFault(uses: readonly Use[]): string[] {
  if (uses.length === 0) return [];
  const names = [...new Set(uses.map(({ name }) => name))];
  const places = uses.map(({ where }) => where);
  return [
    `tests with ${listed(names)} and not with the runner and the assertions of Bun, and no document gives a reason: ${listed(places)}`,
  ];
}

const NOTED =
  "A document names this together with Bun. Look whether it gives a good reason not to use what Bun has.";
const PARTLY = "Bun has something like this package. Look whether that is enough.";
const FOR_NODE =
  "These tests use what Node.js has for tests. Look whether there is a reason not to use `bun:test`.";
const OTHERS = "Look whether it is written down what this package does that Bun does not.";

function withoutFault(signals: Verdict["signals"], facts: Facts, noted: readonly Use[]): Verdict {
  const partly = facts.dependencies.filter(({ name }) => PARTLY_COVERED.has(name));
  const others = facts.dependencies.filter(({ instead }) => instead === undefined);
  const questions = [
    { places: noted, text: NOTED },
    { places: facts.testsForNode, text: FOR_NODE },
    { places: partly, text: PARTLY },
    { places: others, text: OTHERS },
  ].filter(({ places }) => places.length > 0);
  const found =
    facts.tests === 0
      ? "there is no test"
      : `${count(facts.tests, "test file")}, and none has an unexplained runner or assertion of another package`;
  return unproven(
    signals,
    [
      `no dependency of the program does only what Bun does itself`,
      found,
      ...questions.map(({ places, text }) => `${named(places)}: ${text}`),
      "A check cannot tell whether a package is worth its place.",
    ],
    questions,
  );
}

/** The paragraphs of the documents that name Bun. A list of changes explains no choice. */
const paragraphsAboutBun = (tree: Tree): string[] =>
  tree.files
    .filter((path) => /\.mdx?$/.test(path) && !/(?:^|\/)CHANGELOG\.md$/i.test(path))
    .flatMap((path) => tree.read(path).split(/\n\s*\n/))
    .filter((paragraph) => /\bbun\b/i.test(paragraph));

function mentions(paragraph: string, name: string): boolean {
  const escaped = name.replace(/[.*+?^${}()|[\]\\/]/g, "\\$&");
  return new RegExp(`(?<![\\w@/-])${escaped}(?![\\w/-])`).test(paragraph);
}
