import { both, type Effect, ignored, maybe, type Shell, STOPS } from "./shell.ts";
import { pathFrom } from "./tree.ts";
import { parseYaml, type Yaml } from "./yaml.ts";

/** What a workflow of GitHub Actions runs, and what becomes of it when that fails. */

export type System = "Linux" | "macOS" | "Windows";

export type Script = {
  readonly text: string;
  readonly line: number;
  /** From the root of the repository, or undefined when the workflow works it out. */
  readonly folder: string | undefined;
  readonly shell: Shell;
  readonly effect: Effect;
  /** Where it runs, or undefined when a check cannot tell. */
  readonly systems: readonly System[] | undefined;
  /** Every value in the matrix of the job. */
  readonly matrix: readonly string[];
};

/** Something that a gate starts and that a check cannot look into. */
export type Obstacle = {
  readonly line: number;
  readonly what: string;
  readonly folder: string | undefined;
};

export type Workflow = {
  readonly scripts: readonly Script[];
  readonly obstacles: readonly Obstacle[];
};

type Job = {
  readonly effect: Effect;
  readonly folder: string | undefined;
  readonly isCheckedOutAtRoot: boolean;
  readonly shell: string | undefined;
  readonly systems: readonly System[] | undefined;
  readonly matrix: readonly string[];
};

const CHANGES = new Set(["merge_group", "pull_request", "pull_request_target", "push", "release"]);
const NO_CHANGES = new Set(["schedule", "workflow_dispatch"]);

/** An action with one of these words in its name can be what an intent asks for. */
const MAY_CHECK =
  /\b(?:audit|biome|check|checks|codecov|coverage|coveralls|dependency-review|eslint|format|lint|linter|osv|osv-scanner|outdated|prettier|quality|renovate|scan|scanner|security|snyk|sonarcloud|sonarqube|test|tests|trivy|tsc|typecheck|typescript)\b/;

export function readWorkflow(source: string): Workflow {
  const document = parseYaml(source);
  const on = at(document, "on");
  const jobs = at(document, "jobs");
  if (on === undefined || jobs?.kind !== "map") throw new Error("this is no workflow");
  const started = startedBy(on);
  const scripts: Script[] = [];
  const obstacles: Obstacle[] = [];
  const common = {
    folder: runDefault(document, "working-directory"),
    shell: runDefault(document, "shell"),
  };
  for (const node of jobs.entries.values()) {
    if (node.kind !== "map") throw new Error("this is no workflow");
    if (isOff(node)) continue;
    const called = at(node, "uses");
    if (called?.kind === "text")
      obstacles.push({ line: called.line, what: `the workflow ${called.text}`, folder: undefined });
    const job = jobOf(node, started, common);
    for (const step of itemsOf(at(node, "steps"))) readStep(step, job, scripts, obstacles);
  }
  return { scripts, obstacles };
}

function readStep(step: Yaml, job: Job, scripts: Script[], obstacles: Obstacle[]): void {
  if (isOff(step)) return;
  const action = at(step, "uses");
  if (action?.kind === "text" && mayCheck(action.text))
    obstacles.push({ line: action.line, what: `the action ${action.text}`, folder: undefined });
  const run = at(step, "run");
  if (run?.kind !== "text") return;
  const folder = job.isCheckedOutAtRoot
    ? folderOf(textAt(step, "working-directory") ?? job.folder)
    : undefined;
  const name = textAt(step, "shell") ?? job.shell;
  const shell = shellOf(name);
  if (shell === undefined) {
    obstacles.push({ line: run.line, what: `a script for ${name}`, folder });
    return;
  }
  // The shell of Windows is PowerShell, which goes on after a command that fails.
  const isPowerShell = name === undefined && job.systems?.includes("Windows") === true;
  const inShell = isPowerShell ? maybe("on Windows it runs in PowerShell") : STOPS;
  const effect = both(both(job.effect, effectOf(step)), inShell);
  const { systems, matrix } = job;
  scripts.push({ text: run.text, line: run.line, folder, shell, effect, systems, matrix });
}

const mayCheck = (action: string): boolean =>
  action.startsWith("./") || MAY_CHECK.test(action.replace(/@.*$/, "").replaceAll("_", "-"));

function jobOf(
  node: Yaml,
  started: Effect,
  common: { folder: string | undefined; shell: string | undefined },
): Job {
  const matrix = at(at(node, "strategy"), "matrix");
  return {
    effect: both(started, effectOf(node)),
    folder: runDefault(node, "working-directory") ?? common.folder,
    isCheckedOutAtRoot: !itemsOf(at(node, "steps")).some(isCheckedOutElsewhere),
    shell: runDefault(node, "shell") ?? common.shell,
    systems: systemsOf(at(node, "runs-on"), matrix),
    matrix: textsIn(matrix),
  };
}

/** Whether a step puts the code of this repository in a folder of its own. */
const isCheckedOutElsewhere = (step: Yaml): boolean =>
  (textAt(step, "uses") ?? "").startsWith("actions/checkout@") &&
  at(at(step, "with"), "path") !== undefined &&
  at(at(step, "with"), "repository") === undefined;

function startedBy(on: Yaml): Effect {
  const events =
    on.kind === "map"
      ? [...on.entries.keys()]
      : on.kind === "list"
        ? on.items.flatMap(textsIn)
        : [on.text];
  if (events.some((event) => CHANGES.has(event))) return STOPS;
  if (events.every((event) => NO_CHANGES.has(event)))
    return ignored("its workflow starts only by hand or on a schedule");
  return maybe("another workflow or event starts it");
}

/** What a job or a step says about when it runs, and about its failure. */
function effectOf(node: Yaml): Effect {
  const condition = expressionOf(textAt(node, "if"));
  const goesOn = textAt(node, "continue-on-error");
  if (goesOn === "true") return ignored("`continue-on-error` hides its failure");
  if (goesOn !== undefined && goesOn !== "false")
    return maybe("`continue-on-error` has a condition");
  if (
    condition === undefined ||
    /^(?:always\(\)|success\(\)|!\s*cancelled\(\)|true)$/.test(condition)
  )
    return STOPS;
  return maybe(`it runs only if ${condition}`);
}

const expressionOf = (text: string | undefined): string | undefined =>
  text === undefined ? undefined : (/^\$\{\{([\s\S]*)\}\}$/.exec(text)?.[1] ?? text).trim();

const isOff = (node: Yaml): boolean => expressionOf(textAt(node, "if")) === "false";

function shellOf(name: string | undefined): Shell | undefined {
  if (name === undefined || name === "sh") return { stopsAtFailure: true, stopsInPipes: false };
  return name === "bash" ? { stopsAtFailure: true, stopsInPipes: true } : undefined;
}

function folderOf(text: string | undefined): string | undefined {
  if (text === undefined) return "";
  return /^\/|\$/.test(text) ? undefined : pathFrom("", text);
}

function systemsOf(runsOn: Yaml | undefined, matrix: Yaml | undefined): System[] | undefined {
  if (runsOn?.kind !== "text") return undefined;
  const path = /^\$\{\{\s*matrix\.([\w.-]+)\s*\}\}$/.exec(runsOn.text)?.[1];
  const names = path === undefined ? [runsOn.text] : inMatrix(matrix, path.split("."));
  const systems = names.map(systemOf);
  const known = systems.filter((system) => system !== undefined);
  return known.length === systems.length && known.length > 0 ? [...new Set(known)] : undefined;
}

function systemOf(name: string): System | undefined {
  if (/^ubuntu-/.test(name)) return "Linux";
  if (/^macos-/.test(name)) return "macOS";
  return /^windows-/.test(name) ? "Windows" : undefined;
}

/** The values of `matrix.<key>.<key>`, from the lists of the matrix and from `include`. */
function inMatrix(matrix: Yaml | undefined, [key = "", ...keys]: readonly string[]): string[] {
  const values = [
    ...itemsOf(at(matrix, key)),
    ...itemsOf(at(matrix, "include")).flatMap((item) => at(item, key) ?? []),
  ];
  const inside = values.map((value) => keys.reduce<Yaml | undefined>(at, value));
  return inside.map((value) => (value?.kind === "text" ? value.text : ""));
}

const runDefault = (node: Yaml, key: string): string | undefined =>
  textAt(at(at(node, "defaults"), "run"), key);

const at = (node: Yaml | undefined, key: string): Yaml | undefined =>
  node?.kind === "map" ? node.entries.get(key) : undefined;

function textAt(node: Yaml | undefined, key: string): string | undefined {
  const value = at(node, key);
  return value?.kind === "text" ? value.text : undefined;
}

const itemsOf = (node: Yaml | undefined): readonly Yaml[] =>
  node?.kind === "list" ? node.items : [];

function textsIn(node: Yaml | undefined): string[] {
  if (node === undefined) return [];
  if (node.kind === "text") return [node.text];
  return (node.kind === "list" ? node.items : [...node.entries.values()]).flatMap(textsIn);
}
