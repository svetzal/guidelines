import {
  describe,
  type Fault,
  judge,
  type Lack,
  lackOf,
  type Project,
  reaches,
  runsThat,
} from "./gate-verdict.ts";
import type { Run } from "./gates.ts";
import { parseJsonc, valueAt } from "./json.ts";
import { argumentsOf, optionOf } from "./programs.ts";
import type { Repository } from "./repository.ts";
import { blanketLintSuppressions } from "./suppressions.ts";
import { isSource } from "./test-files.ts";
import { foldersUpFrom, pathFrom, type Tree } from "./tree.ts";
import { count, listed, notApplicable, type Verdict } from "./verdict.ts";

/** Whether the gates run the formatter and the linter of Biome, and stop for what they find. */

type Facet = { readonly runs: readonly Run[]; readonly lacks: readonly Lack[] };

/** craftsperson/typescript/apply-consistent-formatting */
export function checkFormatting(tree: Tree, project: Project): Verdict {
  if (!tree.files.some(isSource)) return NO_CODE;
  return judge(project, { ...formatting(tree, project), faults: [], limit: FORMATTED });
}

/** craftsperson/typescript/require-zero-lint-warnings */
export function checkLintWarnings(tree: Tree, project: Project): Verdict {
  if (!tree.files.some(isSource)) return NO_CODE;
  return judge(project, { ...linting(tree, project), faults: [], limit: LINTED });
}

/** craftsperson/typescript/bun-cli/gate-on-clean-lint-and-format */
export function checkLintAndFormat(tree: Tree, project: Project): Verdict {
  if (!tree.files.some(isSource)) return NO_CODE;
  const [format, lint] = [formatting(tree, project), linting(tree, project)];
  return judge(project, {
    runs: [...new Set([...lint.runs, ...format.runs])],
    lacks: [...lint.lacks, ...format.lacks],
    faults: blanketFaults(tree),
    limit: `${LINTED} Nor can it tell whether the reason in a biome-ignore comment is a good one.`,
  });
}

const NO_CODE = notApplicable(
  { source_files: 0 },
  "there is no TypeScript or JavaScript of the project's own",
);
const FORMATTED =
  "A check cannot tell whether the last run of the gate passed, or which files the settings of Biome leave out.";
const LINTED =
  "A check cannot tell whether the last run of the gate passed, or which rules and files the settings of Biome leave out.";

function blanketFaults(tree: Tree): Fault[] {
  const places = blanketLintSuppressions(tree);
  if (places.length === 0) return [];
  const names = places.map(({ where, line }) => `${where}:${line}`);
  return [
    {
      text: `${count(places.length, "biome-ignore comment")} that names no single rule, so it hides every other problem there too: ${listed(names)}`,
      places,
    },
  ];
}

const OTHER_FORMATTERS = /^(?:dprint|oxfmt|prettier|prettierd)$/;
const OTHER_LINTERS = /^(?:eslint|oxlint|standard|tslint|xo)$/;

function formatting(tree: Tree, project: Project): Facet {
  const { gates } = project;
  const biome = biomeRuns(tree, project).filter((run) => covers(run, "format", project));
  const looksForChanges = gates.runs.some(({ words }) =>
    /^git diff .*(?:--exit-code|--quiet)/.test(words.join(" ")),
  );
  const isCheck = (run: Run): boolean => biome.includes(run) && (looksForChanges || !writes(run));
  const { counted, lost } = runsThat(gates, isCheck);
  if (counted.length > 0) return { runs: counted, lacks: [] };
  const near = biome.filter(writes);
  const others = gates.runs.filter(({ words }) => OTHER_FORMATTERS.test(words[0] ?? ""));
  return {
    runs: [],
    lacks: [
      ...lackOf("no gate stops for code that Biome would format in another way", lost),
      ...near.slice(0, 1).map((run) => ({
        text: `${describe(run)}: that rewrites the files and passes`,
        runs: [run],
      })),
      ...others
        .slice(0, 1)
        .map((run) => ({ text: `${describe(run)}, and this intent asks for Biome`, runs: [run] })),
    ],
  };
}

function linting(tree: Tree, project: Project): Facet {
  const biome = biomeRuns(tree, project).filter((run) => covers(run, "lint", project));
  const { counted, lost } = runsThat(
    project.gates,
    (run) => biome.includes(run) && stopsForWarnings(run),
  );
  if (counted.length > 0) return { runs: counted, lacks: [] };
  const near = biome.filter((run) => !stopsForWarnings(run));
  const others = project.gates.runs.filter(({ words }) => OTHER_LINTERS.test(words[0] ?? ""));
  return {
    runs: [],
    lacks: [
      ...lackOf("no gate stops for a warning of the linter of Biome", lost),
      ...near
        .slice(0, 1)
        .map((run) => ({ text: `${describe(run)}: ${whyWarningsPass(run)}`, runs: [run] })),
      ...others
        .slice(0, 1)
        .map((run) => ({ text: `${describe(run)}, and this intent asks for Biome`, runs: [run] })),
    ],
  };
}

const writes = ({ words }: Run): boolean =>
  words.some((word) => /^--(?:write|fix|apply|apply-unsafe)$/.test(word));

/** With `--diagnostic-level=error`, Biome passes over warnings before it counts them. */
const hidesWarnings = ({ words }: Run): boolean =>
  optionOf(words, "--diagnostic-level") === "error";
const stopsForWarnings = (run: Run): boolean =>
  run.words.includes("--error-on-warnings") && !hidesWarnings(run);

const whyWarningsPass = (run: Run): string =>
  hidesWarnings(run)
    ? "--diagnostic-level=error leaves warnings out, so none stops it"
    : "without --error-on-warnings it passes with warnings";

const WITH_VALUE = new Set([
  "--colors",
  "--config-path",
  "--diagnostic-level",
  "--files-max-size",
  "--log-file",
  "--log-kind",
  "--log-level",
  "--max-diagnostics",
  "--only",
  "--reporter",
  "--reporter-file",
  "--since",
  "--skip",
  "--stdin-file-path",
  "--threads",
]);

function biomeRuns(tree: Tree, { repository, gates }: Project): Run[] {
  return gates.runs.filter(({ words, folder }) => {
    const [, ...paths] = argumentsOf(words.slice(1), WITH_VALUE);
    return words[0] === "biome" && reaches(repository, tree.files, folder, paths);
  });
}

/** Whether a run of Biome formats, or lints, as far as its options and settings show it. */
function covers({ words, folder }: Run, part: "format" | "lint", { repository }: Project): boolean {
  const [command = ""] = argumentsOf(words.slice(1), WITH_VALUE);
  const tool = part === "format" ? "formatter" : "linter";
  if (command !== "check" && command !== "ci" && command !== part) return false;
  if (optionOf(words, `--${tool}-enabled`) === "false") return false;
  const hasOtherSettings = optionOf(words, "--config-path") !== undefined;
  return folder === undefined || hasOtherSettings || !isSwitchedOff(repository, folder, tool);
}

const SETTINGS = ["biome.json", "biome.jsonc", ".biome.json", ".biome.jsonc"];

function isSwitchedOff(
  repository: Repository,
  folder: string,
  tool: "formatter" | "linter",
): boolean {
  const settings = foldersUpFrom(folder)
    .flatMap((above) => SETTINGS.map((name) => pathFrom(above, name)))
    .map((path) => repository.read(path))
    .find((text) => text !== undefined);
  const content = settings === undefined ? undefined : parseJsonc(settings);
  return (
    valueAt(content, tool, "enabled") === false ||
    valueAt(content, "javascript", tool, "enabled") === false
  );
}
