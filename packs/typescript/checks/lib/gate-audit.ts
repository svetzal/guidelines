import {
  describe,
  judge,
  type Lack,
  lackOf,
  type Project,
  placesOf,
  runsThat,
} from "./gate-verdict.ts";
import { isAbout, isInside, packageIn, type Run } from "./gates.ts";
import { parseJson, valueAt } from "./json.ts";
import { packagesOf } from "./packages.ts";
import { optionOf } from "./programs.ts";
import { pathFrom, type Tree } from "./tree.ts";
import { notApplicable, type Verdict } from "./verdict.ts";

/** What lets a moderate finding through. */
const TOO_HIGH = /^(?:critical|high|none)$/;
const OTHER_AUDITS = /^(?:audit-ci|auditjs|better-npm-audit|grype|osv-scanner|retire|snyk|trivy)$/;

/**
 * craftsperson/typescript/audit-known-dependency-vulnerabilities: a gate runs `npm audit`,
 * and a finding that is moderate or worse stops it.
 */
export function checkAudit(tree: Tree, project: Project): Verdict {
  if (packagesOf(tree).all.every((one) => one.dependencies.size === 0))
    return notApplicable({ dependencies: 0 }, "no package.json names a dependency");
  const isOfProject = (run: Run): boolean => audits(run) && looksAt(project, run);
  const { counted, lost } = runsThat(project.gates, isOfProject);
  const strict = counted.filter(({ words }) => !TOO_HIGH.test(levelOf(words)));
  const other = strict.filter(({ words }) => words[0] !== "npm");
  const isOnlyOther = strict.length > 0 && other.length === strict.length;
  return judge(project, {
    runs: strict,
    lacks: strict.length > 0 ? [] : lacksOf(counted, lost),
    faults: [],
    notes: isOnlyOther ? [OTHER] : [],
    questions: isOnlyOther ? [{ places: placesOf(project, other), text: OTHER }] : [],
    limit:
      "A check cannot tell what the audit finds today, whether each finding was resolved, or whether an option such as --omit leaves out a package that matters.",
  });
}

const OTHER =
  "The intent asks for `npm audit`. Decide whether this audit does the same for this project.";

function lacksOf(lenient: readonly Run[], lost: readonly Run[]): Lack[] {
  return [
    ...lackOf(
      "no gate stops for a dependency with a known vulnerability that is moderate or worse",
      lost,
    ),
    ...lenient.slice(0, 1).map((run) => ({
      text: `${describe(run)}, which passes with a moderate finding`,
      runs: [run],
    })),
  ];
}

const levelOf = (words: readonly string[]): string =>
  optionOf(words, "--audit-level", "--severity", "--level") ?? "";

function audits({ words }: Run): boolean {
  const [name = "", ...rest] = words;
  if (OTHER_AUDITS.test(name)) return true;
  if (!/^(?:bun|npm|pnpm|yarn)$/.test(name)) return false;
  const [command, action] = name === "yarn" && rest[0] === "npm" ? rest.slice(1) : rest;
  return command === "audit" && action !== "fix" && action !== "signatures";
}

/** An audit above the project looks at its packages only when it is a workspace there. */
function looksAt({ repository }: Project, { folder }: Run): boolean {
  if (folder === undefined || isInside(folder, repository.project)) return true;
  if (!isAbout(repository, folder)) return false;
  const text = repository.read(pathFrom(folder, "package.json"));
  const hasWorkspaces =
    valueAt(parseJson(text ?? ""), "workspaces") !== undefined ||
    repository.read(pathFrom(folder, "pnpm-workspace.yaml")) !== undefined;
  return packageIn(repository, folder) !== undefined && hasWorkspaces;
}
