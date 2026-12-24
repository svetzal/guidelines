import { posix } from "node:path";
import { compiles, isOneOf, outputOf } from "./executables.ts";
import { isRecord, parseJson, valueAt } from "./json.ts";
import { type Package, readPackage } from "./packages.ts";
import { type Program, readProgram } from "./programs.ts";
import { HONE, type Repository } from "./repository.ts";
import {
  both,
  type Command,
  commandsOf,
  type Effect,
  ignored,
  type Shell,
  STOPS,
} from "./shell.ts";
import { folderOf, foldersUpFrom, pathFrom } from "./tree.ts";
import { readWorkflow, type Script, type System } from "./workflows.ts";

/**
 * What the gates of a project run: the commands in `.hone-gates.json` and in the workflows
 * of GitHub, and in the scripts of `package.json` that those start. What a check cannot
 * follow is listed too, because a check cannot tell what is in it.
 */
export type Gates = {
  readonly runs: readonly Run[];
  readonly obstacles: readonly Obstacle[];
  /** The files that say what the gates run. */
  readonly files: readonly string[];
};

export type Source = { readonly path: string; readonly line: number | undefined };

export type Run = {
  /** The program, behind what only starts it, and its arguments. */
  readonly words: readonly string[];
  /** From the root of the repository, or undefined when a script works it out. */
  readonly folder: string | undefined;
  readonly effect: Effect;
  readonly source: Source;
  /** The command as the gate has it, and as a script has it. */
  readonly shown: string;
  readonly origin: "hone" | "workflow";
  /** Where a workflow runs it, or undefined when a check cannot tell. */
  readonly systems: readonly System[] | undefined;
  readonly matrix: readonly string[];
};

/** `what` is a command as the gate has it, or the path of a file. */
export type Obstacle = { readonly source: Source; readonly what: string };

type Context = Omit<Run, "words" | "shown"> & {
  readonly shell: Shell;
  /** The command of the gate, and the scripts between it and what runs. */
  readonly trail: readonly string[];
  readonly started: readonly string[];
};

type Found = {
  readonly runs: Run[];
  readonly obstacles: (Obstacle & Pick<Run, "folder" | "words">)[];
};

/** `sh -c`, which hone and the package managers use. */
const PLAIN: Shell = { stopsAtFailure: false, stopsInPipes: false };

export function gatesOf(repository: Repository): Gates {
  const found: Found = { runs: [], obstacles: [] };
  for (const path of repository.gateFiles) {
    const block = (): void => {
      found.obstacles.push({
        source: { path, line: undefined },
        what: path,
        folder: "",
        words: [],
      });
    };
    const text = repository.read(path);
    if (text === undefined) block();
    else if (posix.basename(path) === HONE) readHone(repository, path, text, found, block);
    else readGitHub(repository, path, text, found, block);
  }
  const outputs = found.runs
    .map(({ words }) => words)
    .filter(compiles)
    .map(outputOf);
  const others = repository.otherGateFiles.map((path) => ({
    source: { path, line: undefined },
    what: path,
  }));
  const unread = found.obstacles.filter(
    ({ folder, words }) => isAbout(repository, folder) && !isOneOf(words[0] ?? "", outputs),
  );
  return {
    runs: found.runs,
    obstacles: [...others, ...unread.map(({ source, what }) => ({ source, what }))],
    files: repository.gateFiles,
  };
}

/** Whether a command in this folder can be about the project: it is in it, or above it. */
export function isAbout({ project }: Repository, folder: string | undefined): boolean {
  if (folder === undefined) return true;
  return isInside(folder, project) || isInside(project, folder);
}

export const isInside = (path: string, folder: string): boolean =>
  folder === "" || path === folder || path.startsWith(`${folder}/`);

function readHone(
  repository: Repository,
  path: string,
  text: string,
  found: Found,
  block: () => void,
): void {
  const gates = valueAt(parseJson(text), "gates");
  if (!Array.isArray(gates)) {
    block();
    return;
  }
  let from = 0;
  for (const gate of gates.filter(isRecord)) {
    const command = gate["command"];
    if (typeof command !== "string") continue;
    const at = text.indexOf(JSON.stringify(command), from);
    if (at >= 0) from = at + 1;
    const line = at < 0 ? undefined : text.slice(0, at).split("\n").length;
    const effect = gate["required"] === false ? ignored("the gate is not required") : STOPS;
    const folder = folderOf(path);
    const context = {
      source: { path, line },
      folder,
      effect,
      shell: PLAIN,
      trail: [],
      started: [],
    };
    follow(
      repository,
      command,
      { ...context, origin: "hone", systems: undefined, matrix: [] },
      found,
    );
  }
}

function readGitHub(
  repository: Repository,
  path: string,
  text: string,
  found: Found,
  block: () => void,
): void {
  let workflow: ReturnType<typeof readWorkflow>;
  try {
    workflow = readWorkflow(text);
  } catch {
    block();
    return;
  }
  for (const { line, what, folder } of workflow.obstacles)
    found.obstacles.push({ source: { path, line }, what, folder, words: [] });
  for (const script of workflow.scripts)
    follow(repository, script.text, contextOf(path, script), found);
}

/** A workflow runs in the folder that has `.github`. */
const contextOf = (path: string, script: Script): Context => ({
  source: { path, line: script.line },
  folder: script.folder === undefined ? undefined : pathFrom(path, `../../../${script.folder}`),
  effect: script.effect,
  shell: script.shell,
  origin: "workflow",
  systems: script.systems,
  matrix: script.matrix,
  trail: [],
  started: [],
});

function follow(repository: Repository, script: string, context: Context, found: Found): void {
  let commands: Command[];
  try {
    commands = commandsOf(script, context.folder ?? "", context.shell);
  } catch {
    const what = shownOf(context.trail.length > 0 ? context.trail : [script.split("\n")[0] ?? ""]);
    found.obstacles.push({ source: context.source, what, folder: context.folder, words: [] });
    return;
  }
  for (const command of commands) followCommand(repository, command, context, found);
}

function followCommand(
  repository: Repository,
  command: Command,
  context: Context,
  found: Found,
): void {
  const text = command.words.join(" ");
  const { path, line } = context.source;
  const isAtGate = context.trail.length === 0;
  const inside: Context = {
    ...context,
    source: { path, line: line === undefined || !isAtGate ? line : line + command.line },
    folder: context.folder === undefined ? undefined : command.folder,
    effect: both(context.effect, command.effect),
    trail: context.trail.at(-1) === text ? context.trail : [...context.trail, text],
  };
  const program = readProgram(command.words);
  if (program.kind === "tool") found.runs.push(runOf(program.words, inside));
  else if (program.kind === "shell")
    follow(repository, program.script, { ...inside, shell: PLAIN }, found);
  else if (program.kind === "obstacle") {
    found.runs.push(runOf(command.words, inside));
    block(command.words, inside, found);
  } else followScripts(repository, command.words, program, inside, found);
}

function block(words: readonly string[], { source, trail, folder }: Context, found: Found): void {
  const program = words.find((word) => !/^\w+=/.test(word)) ?? "";
  found.obstacles.push({ source, what: shownOf(trail), folder, words: [program] });
}

function runOf(words: readonly string[], context: Context): Run {
  const { folder, effect, source, origin, systems, matrix, trail } = context;
  return { words, folder, effect, source, origin, systems, matrix, shown: shownOf(trail) };
}

/** The command of the gate, and what that comes down to. */
function shownOf([first = "", ...others]: readonly string[]): string {
  const last = others.at(-1);
  return last === undefined ? `\`${first}\`` : `\`${first}\`, which runs \`${last}\``;
}

type Scripts = Extract<Program, { kind: "script" | "scripts" }>;

function followScripts(
  repository: Repository,
  words: readonly string[],
  program: Scripts,
  context: Context,
  found: Found,
): void {
  const folder =
    context.folder === undefined ? undefined : pathFrom(context.folder, program.folder);
  const elsewhere = program.kind === "script" ? program.elsewhere : undefined;
  if (folder === undefined || elsewhere === "*") {
    block(words, context, found);
    return;
  }
  const own = packageAbove(repository, folder);
  const one = elsewhere === undefined ? own : workspaceOf(repository, own, elsewhere);
  if (elsewhere !== undefined && one === undefined) {
    block(words, context, found);
    return;
  }
  if (program.kind === "scripts") {
    for (const name of program.names) followScript(repository, one, name, [], context, found);
    return;
  }
  const { name, args, otherwise } = program;
  if (one?.scriptsByName.has(name)) {
    for (const each of [`pre${name}`, name, `post${name}`])
      followScript(repository, one, each, each === name ? args : [], context, found);
  } else if (otherwise !== undefined) {
    followCommand(repository, { words: otherwise, line: 0, folder, effect: STOPS }, context, found);
  }
}

function followScript(
  repository: Repository,
  one: Package | undefined,
  name: string,
  args: readonly string[],
  context: Context,
  found: Found,
): void {
  const script = one?.scriptsByName.get(name);
  const key = `${one?.path} ${name}`;
  if (one === undefined || script === undefined || context.started.includes(key)) return;
  const quoted = args.map((arg) =>
    /^[\w./:=@-]+$/.test(arg) ? arg : `'${arg.replaceAll("'", "")}'`,
  );
  const started = [...context.started, key];
  const text = [script, ...quoted].join(" ");
  follow(repository, text, { ...context, folder: one.folder, shell: PLAIN, started }, found);
}

/** The package that a package manager takes in this folder: the nearest one. */
function packageAbove(repository: Repository, folder: string): Package | undefined {
  for (const above of foldersUpFrom(folder)) {
    const one = packageIn(repository, above);
    if (one !== undefined) return one;
  }
  return undefined;
}

export function packageIn(repository: Repository, folder: string): Package | undefined {
  const path = pathFrom(folder, "package.json");
  const text = repository.read(path);
  return text === undefined ? undefined : readPackage(path, text);
}

/** A workspace by its folder, or the project itself by its name. */
function workspaceOf(
  repository: Repository,
  from: Package | undefined,
  name: string,
): Package | undefined {
  const project = packageIn(repository, repository.project);
  if (project?.name === name) return project;
  return packageIn(repository, pathFrom(from?.folder ?? "", name));
}
