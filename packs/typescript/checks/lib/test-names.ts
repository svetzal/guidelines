import { discover, type Finding } from "./discovery.ts";
import { packagesOf } from "./packages.ts";
import { isSpecName, testFiles } from "./test-files.ts";
import type { Tree } from "./tree.ts";
import { count, listed, notApplicable, refuted, unproven, type Verdict } from "./verdict.ts";

type Misnamed = { readonly where: string; readonly should_be: string };
type Missed = Extract<Finding, { state: "missed" }>;

type Facts = {
  readonly tests: number;
  readonly misnamed: readonly Misnamed[];
  readonly missed: readonly Missed[];
  readonly unknown: readonly Extract<Finding, { state: "unknown" }>[];
  /** The specs of which no package.json shows the runner. */
  readonly unclaimed: number;
  /** The package.json files that are not JSON. */
  readonly unread: readonly string[];
};

/**
 * craftsperson/typescript/name-tests-as-specifications: every test file has a name that
 * ends in `_spec`, and the runner of the specs finds that name.
 */
export function checkTestNames(tree: Tree): Verdict {
  const facts = factsOf(tree);
  if (facts.tests === 0) return notApplicable({ test_files: 0 }, "there is no test file");
  const signals = signalsOf(facts);
  const { misnamed, missed, unknown } = facts;
  if (misnamed.length + missed.length > 0) {
    const evidence = [...misnamedEvidence(misnamed), ...missedEvidence(missed), ...notes(facts)];
    return refuted(signals, evidence, [
      ...misnamed,
      ...missed.map(({ settings }) => ({ where: settings })),
    ]);
  }
  const found = `the name of each of the ${count(facts.tests, "test file")} ends in _spec`;
  return unproven(
    signals,
    [found, ...notes(facts), LIMIT],
    [{ places: unknown.map(({ spec }) => ({ where: spec })), text: UNKNOWN_SETTINGS }],
  );
}

function factsOf(tree: Tree): Facts {
  const tests = testFiles(tree);
  const specs = tests.filter((test) => isSpecName(test.path)).map((test) => test.path);
  const findings = discover(tree, specs);
  return {
    tests: tests.length,
    misnamed: tests
      .filter((test) => !isSpecName(test.path))
      .map((test) => ({ where: test.path, should_be: test.asSpec })),
    missed: findings.filter((finding) => finding.state === "missed"),
    unknown: findings.filter((finding) => finding.state === "unknown"),
    unclaimed: findings.filter((finding) => finding.state === "no runner known").length,
    unread: packagesOf(tree)
      .all.filter((one) => !one.readable)
      .map((one) => one.path),
  };
}

function signalsOf({ tests, misnamed, missed, unknown, unclaimed, unread }: Facts) {
  return {
    test_files: tests,
    misnamed,
    specs_that_the_runner_misses: missed.map(({ spec, runner, settings }) => ({
      where: spec,
      runner,
      settings,
    })),
    specs_with_settings_that_cannot_be_read: unknown.map(({ spec, runner }) => ({
      where: spec,
      runner,
    })),
    specs_without_a_known_runner: unclaimed,
    files_that_cannot_be_parsed: unread.map((path) => ({ where: path })),
  };
}

const LIMIT =
  "A check cannot tell whether a spec states what the program has to do, or only runs its code.";
const UNKNOWN_SETTINGS =
  "The settings of the test runner have a part that this check cannot read. Look whether the runner finds these specs.";

function misnamedEvidence(misnamed: readonly Misnamed[]): string[] {
  if (misnamed.length === 0) return [];
  const names = misnamed.map(({ where, should_be }) => `${where} (should be ${should_be})`);
  return [
    `${count(misnamed.length, "test file")} with a name that does not end in _spec: ${listed(names)}`,
  ];
}

function missedEvidence(missed: readonly Missed[]): string[] {
  const groups = Map.groupBy(missed, ({ runner, settings }) => `${runner}\n${settings}`);
  return [...groups.values()].flatMap((group) => {
    const [first] = group;
    if (first === undefined) return [];
    const specs = listed(group.map(({ spec }) => spec));
    return `${first.runner} does not run ${count(group.length, "spec")}, because the patterns it looks for do not match the name: ${specs}. Set them in ${first.settings}.`;
  });
}

/** What the verdict does not rest on, and a reader has to know. */
function notes({ unclaimed, unknown, unread }: Facts): string[] {
  const specs = unknown.map(({ spec }) => spec);
  return [
    ...(unclaimed === 0
      ? []
      : [`no package.json shows which runner runs ${count(unclaimed, "spec")}`]),
    ...(specs.length === 0 ? [] : [`${UNKNOWN_SETTINGS} ${listed(specs)}`]),
    ...(unread.length === 0 ? [] : [`not JSON, so not read: ${listed(unread)}`]),
  ];
}
