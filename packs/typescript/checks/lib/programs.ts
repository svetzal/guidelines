import { posix } from "node:path";

/** What the words of a command start, behind the programs that only start another one. */

export type Program =
  /** A program with its arguments. The first word is only its name when it is installed. */
  | { readonly kind: "tool"; readonly words: readonly string[] }
  /** A script of `package.json`. */
  | {
      readonly kind: "script";
      readonly name: string;
      readonly args: readonly string[];
      readonly folder: string;
      /** The workspace that a package manager is told to go to, which can be `*`. */
      readonly elsewhere: string | undefined;
      /** What runs when there is no script with the name. */
      readonly otherwise: readonly string[] | undefined;
    }
  /** The scripts of `package.json` that start by themselves. */
  | { readonly kind: "scripts"; readonly names: readonly string[]; readonly folder: string }
  | { readonly kind: "shell"; readonly script: string }
  /** What a check cannot look into. */
  | { readonly kind: "obstacle" };

const OBSTACLE: Program = { kind: "obstacle" };

/** Programs that run what their own files say. */
const TASK_RUNNERS =
  /^(?:act|ant|bazel|concurrently|dagger|earthly|gradle|gradlew|grunt|gulp|invoke|just|lage|lefthook|lerna|lint-staged|make|mise|moon|npm-run-all2?|nox|nx|overcommit|parallel|pre-commit|rake|run-p|run-s|rush|task|tox|turbo|wireit|xargs)$/;
/** `cargo run`, `uv run` and the like start a program of the repository. */
const RUNS_ITS_OWN =
  /^(?:cargo (?:run|xtask|make)|(?:deno|dotnet|go|hatch|mix|poetry|swift|uv) (?:run|task))$/;
const SHELLS = new Set(["bash", "sh", "zsh", "dash", "source", ".", "eval"]);
const SCRIPT_RUNNERS = /^(?:node|bun|deno|tsx|ts-node|python[\d.]*|ruby|perl|php)$/;
const SCRIPT_FILE = /\.(?:[cm]?[jt]sx?|sh|bash|py|rb|pl|php)$/;
/** Folders that a build writes to. A program there is a product, and no script. */
const BUILT = /(?:^|\/)(?:_build|build|dist|out|target)\//;
const MANAGERS = new Set(["npm", "pnpm", "yarn", "bun"]);

/** Options of a package manager with a value that is a word of its own. */
const WITH_VALUE = new Set([
  "--cwd",
  "-C",
  "--dir",
  "--prefix",
  "-w",
  "--workspace",
  "--filter",
  "-F",
  "--loglevel",
  "--env-file",
  "--preload",
  "-r",
  "--config",
  "-c",
  "-p",
  "--package",
  "--import",
  "--require",
]);

/** What a package manager does itself, so that a script with the name does not start. */
const OWN: Readonly<Record<string, RegExp>> = {
  npm: /./,
  bun: /^(?:add|audit|build|create|info|init|install|link|outdated|patch|pm|publish|remove|repl|test|update|upgrade|why)$/,
  pnpm: /^(?:add|audit|deploy|fetch|install|link|list|outdated|pack|publish|rebuild|remove|setup|store|update)$/,
  yarn: /^(?:add|audit|cache|config|info|install|link|npm|outdated|pack|plugin|publish|remove|set|up|upgrade|why)$/,
};

export function readProgram(all: readonly string[]): Program {
  const words = withoutStarters(all);
  const [first = "", ...args] = words;
  const name = nameOf(first);
  if (MANAGERS.has(name)) return ofManager(name, args);
  if (name === "npx" || name === "bunx") return ofRunner(args);
  if (SHELLS.has(name)) return ofShell(args);
  if (name === "node" && /(?:^|\/)node_modules\//.test(firstFile(args) ?? ""))
    return readProgram(args.slice(args.indexOf(firstFile(args) ?? "")));
  if (SCRIPT_RUNNERS.test(name) && startsFile(args)) return OBSTACLE;
  if (TASK_RUNNERS.test(name) || RUNS_ITS_OWN.test(`${name} ${args[0]}`)) return OBSTACLE;
  if (/^\$(?!\{\{)/.test(name) || isScriptFile(name)) return OBSTACLE;
  return { kind: "tool", words: [name, ...args] };
}

/** Without what is put before a command: `CI=1`, `env`, `timeout 60` and the like. */
function withoutStarters(words: readonly string[]): readonly string[] {
  const [first = "", ...rest] = words;
  if (/^\w+=/.test(first)) return withoutStarters(rest);
  if (/^(?:command|cross-env|env|exec|nice|nohup|sudo|time|xvfb-run)$/.test(first))
    return withoutStarters(rest.slice(leadingOptions(rest)));
  if (first === "timeout") return withoutStarters(rest.slice(leadingOptions(rest) + 1));
  return words;
}

function leadingOptions(words: readonly string[]): number {
  const end = words.findIndex((word) => !word.startsWith("-"));
  return end < 0 ? words.length : end;
}

/** `biome` for `./node_modules/.bin/biome` and `@biomejs/biome@2.6.0`. */
function nameOf(word: string): string {
  if (/(?:^|\/)(?:node_modules|\.bun\/bin|\.bin)\//.test(word)) return posix.basename(word);
  if (/^@[\w.-]+\/[\w.-]+(?:@.*)?$/.test(word)) {
    const [scope = "", name = ""] = word.replace(/(.)@.*$/, "$1").split("/");
    return scope === "@typescript" && name === "native-preview" ? "tsgo" : name;
  }
  return word.includes("/") || word.startsWith("$") ? word : word.replace(/(.)@[\w.^~-]+$/, "$1");
}

const isScriptFile = (word: string): boolean =>
  !BUILT.test(word) && !word.startsWith("/") && (word.includes("/") || SCRIPT_FILE.test(word));

const firstFile = (args: readonly string[]): string | undefined => argumentsOf(args)[0];

/** Whether Node.js, Bun, Python and the like are given a file, and not told what to do. */
function startsFile(args: readonly string[]): boolean {
  if (args.some((arg) => /^(?:-[a-z]*[empc]|--eval|--print|--check|--test|--version)$/.test(arg)))
    return false;
  return firstFile(args) !== undefined;
}

/** The arguments that are no options, and no value of one. */
export function argumentsOf(
  args: readonly string[],
  withValue: ReadonlySet<string> = WITH_VALUE,
): string[] {
  return args.filter((arg, at) => !arg.startsWith("-") && !withValue.has(args[at - 1] ?? ""));
}

/** The value of an option: `--level=high` or `--level high`. */
export function optionOf(
  words: readonly string[],
  ...names: readonly string[]
): string | undefined {
  for (const [at, word] of words.entries()) {
    if (names.includes(word)) return words[at + 1] ?? "";
    const name = names.find((one) => word.startsWith(`${one}=`));
    if (name !== undefined) return word.slice(name.length + 1);
  }
  return undefined;
}

function ofShell(args: readonly string[]): Program {
  const at = args.findIndex((arg) => /^-[a-z]*c$/.test(arg));
  const script = at < 0 ? undefined : args[at + 1];
  return script === undefined ? OBSTACLE : { kind: "shell", script };
}

/** `npx [options] tool`, `npm exec -- tool` and the like. */
function ofRunner(args: readonly string[]): Program {
  const call = optionOf(args, "-c", "--call");
  if (call !== undefined) return { kind: "shell", script: call };
  const at = args.findIndex(
    (arg, index) => !arg.startsWith("-") && !/^(?:-p|--package)$/.test(args[index - 1] ?? ""),
  );
  return at < 0 ? { kind: "tool", words: ["npx"] } : readProgram(args.slice(at));
}

function ofManager(manager: string, args: readonly string[]): Program {
  const folder = optionOf(beforeDashes(args), "--cwd", "-C", "--dir", "--prefix") ?? "";
  const elsewhere = workspaceIn(manager, beforeDashes(args));
  const at = args.findIndex(
    (arg, index) => !arg.startsWith("-") && !takesValue(manager, args[index - 1] ?? ""),
  );
  const command = args[at] ?? "";
  const rest = at < 0 ? [] : args.slice(at + 1);
  const script = (
    name: string,
    given: readonly string[],
    otherwise?: readonly string[],
  ): Program => ({
    kind: "script",
    name,
    args: given[0] === "--" ? given.slice(1) : given,
    folder,
    elsewhere,
    otherwise,
  });
  if (/^(?:exec|x|dlx)$/.test(command)) return ofRunner(rest.filter((arg) => arg !== "--"));
  if (command === "run" || command === "run-script") return ofRun(manager, rest, script);
  if (/^(?:ci|i|install)$/.test(command) || (manager === "yarn" && command === ""))
    return { kind: "scripts", names: ["preinstall", "install", "postinstall", "prepare"], folder };
  if (command === "publish" || command === "pack")
    return { kind: "scripts", names: ["prepublishOnly", "prepack", "prepare", "postpack"], folder };
  if (manager !== "bun" && /^(?:t|test|start)$/.test(command))
    return script(command === "t" ? "test" : command, rest);
  if (command === "" || OWN[manager]?.test(command))
    return { kind: "tool", words: [manager, command, ...rest] };
  if (SCRIPT_FILE.test(command) || command.includes("/")) return OBSTACLE;
  if (manager === "yarn" && command === "workspace")
    return {
      kind: "script",
      name: rest[1] ?? "",
      args: rest.slice(2),
      folder,
      elsewhere: rest[0],
      otherwise: undefined,
    };
  if (manager === "yarn" && command === "workspaces") return OBSTACLE;
  return script(command, rest, [command, ...rest]);
}

function ofRun(
  manager: string,
  rest: readonly string[],
  script: (name: string, given: readonly string[], otherwise?: readonly string[]) => Program,
): Program {
  const at = rest.findIndex(
    (arg, index) => !arg.startsWith("-") && !takesValue(manager, rest[index - 1] ?? ""),
  );
  if (at < 0) return { kind: "tool", words: [manager, "run"] };
  const name = rest[at] ?? "";
  if (SCRIPT_FILE.test(name) || name.startsWith("./")) return OBSTACLE;
  const given = rest.slice(at + 1).filter((_, index, all) => !isWorkspaceOption(all, index));
  return script(name, given, manager === "npm" ? undefined : [name, ...given]);
}

/** `-r` has a value for Bun only, where it loads a module first. */
const takesValue = (manager: string, option: string): boolean =>
  WITH_VALUE.has(option) && (option !== "-r" || manager === "bun");

const isWorkspaceOption = (args: readonly string[], at: number): boolean =>
  /^(?:-w|--workspace)(?:=|$)/.test(args[at] ?? "") ||
  /^(?:-w|--workspace)$/.test(args[at - 1] ?? "");

function beforeDashes(args: readonly string[]): readonly string[] {
  const at = args.indexOf("--");
  return at < 0 ? args : args.slice(0, at);
}

function workspaceIn(manager: string, args: readonly string[]): string | undefined {
  const isAll = args.some(
    (arg) => /^(?:--workspaces|--recursive)$/.test(arg) || (arg === "-r" && manager === "pnpm"),
  );
  if (isAll) return "*";
  if (manager === "npm") return optionOf(args, "-w", "--workspace");
  return manager === "yarn" ? undefined : optionOf(args, "--filter", "-F");
}
