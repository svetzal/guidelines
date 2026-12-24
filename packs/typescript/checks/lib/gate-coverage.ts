import { type Coverage, coverageIn, readBunfig } from "./coverage-settings.ts";
import { judge, type Lack, lackOf, type Project, runsThat } from "./gate-verdict.ts";
import { isAbout, type Run } from "./gates.ts";
import type { Repository } from "./repository.ts";
import { browserTests, testFiles } from "./test-files.ts";
import { pathFrom, type Tree } from "./tree.ts";
import { notApplicable, type Verdict } from "./verdict.ts";

/** craftsperson/typescript/enforce-coverage-threshold */
export function checkCoverage(tree: Tree, project: Project): Verdict {
  const isBrowserTest = browserTests(tree);
  if (testFiles(tree).every(({ path }) => isBrowserTest(path)))
    return notApplicable(
      { tests_of_modules: 0 },
      "there is no test that runs the modules of the project",
    );
  return judgeCoverage(tree, project, () => true, "no gate measures the coverage of the tests");
}

/** craftsperson/typescript/bun-cli/gate-regressions-with-coverage */
export function checkBunCoverage(tree: Tree, project: Project): Verdict {
  const isBun = ({ words }: Run): boolean => words[0] === "bun";
  return judgeCoverage(tree, project, isBun, "no gate runs `bun test` and measures the coverage");
}

function judgeCoverage(
  tree: Tree,
  project: Project,
  isWanted: (run: Run) => boolean,
  nothingMeasures: string,
): Verdict {
  const { repository, gates } = project;
  const coverages = new Map(gates.runs.map((run) => [run, coverageOf(tree, repository, run)]));
  const measures = (run: Run): boolean =>
    isWanted(run) && isAbout(repository, run.folder) && coverages.get(run)?.measures === true;
  const { counted, lost } = runsThat(gates, measures);
  const compared = counted.filter((run) => coverages.get(run)?.compares !== "no");
  const isUnknown = compared.every((run) => coverages.get(run)?.compares === "unknown");
  return judge(project, {
    runs: compared,
    lacks: compared.length > 0 ? [] : lacksOf(counted, lost, nothingMeasures),
    faults: [],
    notes: compared.length > 0 && isUnknown ? [UNKNOWN] : [],
    limit:
      "A check cannot tell whether the last run of the gate passed, or whether the tests assert what matters in edge cases and failures.",
  });
}

const UNKNOWN =
  "The settings of the test runner have a part that this check cannot read. Look whether a run fails below a threshold.";

const lacksOf = (counted: readonly Run[], lost: readonly Run[], nothing: string): Lack[] =>
  counted.length === 0
    ? lackOf(nothing, lost)
    : lackOf(
        "the coverage is measured and there is no threshold, so no drop stops a gate",
        counted,
      );

const NOTHING: Coverage = { measures: false, compares: "no" };

/** What a command does about coverage, from its options and the settings that it reads. */
function coverageOf(tree: Tree, repository: Repository, { words, folder }: Run): Coverage {
  const [name = "", first] = words;
  const text = words.join(" ");
  if (/\s--(?:help|version|listTests|coverage=false|no-coverage)\b/.test(text)) return NOTHING;
  if (name === "jest")
    return asked(
      text,
      /\s--(?:coverage|collectCoverage)\b/,
      /\s--coverageThreshold\b/,
      coverageIn(tree, "jest"),
    );
  if (name === "vitest")
    return asked(text, /\s--coverage\b/, /\s--coverage\.thresholds?\b/, coverageIn(tree, "vitest"));
  if (name === "bun" && first === "test")
    return asked(text, /\s--coverage(?:\s|$)/, /$^/, bunfigOf(repository, folder));
  if (name === "c8" || name === "nyc")
    return asked(text, /^/, /check-coverage/, settingsOfC8(repository, folder));
  if (name === "node" && words.includes("--test"))
    return asked(
      text,
      /--experimental-test-coverage/,
      /--test-coverage-(?:lines|branches|functions)/,
      NOTHING,
    );
  return /^(?:cypress|karma|tap|web-test-runner|wtr)$/.test(name)
    ? { measures: true, compares: "unknown" }
    : NOTHING;
}

const asked = (text: string, measures: RegExp, compares: RegExp, settings: Coverage): Coverage => ({
  measures: settings.measures || measures.test(text),
  compares: compares.test(text) ? "yes" : settings.compares,
});

function bunfigOf(repository: Repository, folder: string | undefined): Coverage {
  const text = repository.read(pathFrom(folder ?? repository.project, "bunfig.toml"));
  return text === undefined ? NOTHING : readBunfig(text);
}

const C8 = [".c8rc", ".c8rc.json", ".nycrc", ".nycrc.json", ".nycrc.yml", "nyc.config.js"];

function settingsOfC8(repository: Repository, folder: string | undefined): Coverage {
  const texts = C8.map((name) => repository.read(pathFrom(folder ?? repository.project, name)));
  const compares = texts.some((text) => text !== undefined && /check-?coverage/i.test(text));
  return { measures: true, compares: compares ? "yes" : "no" };
}
