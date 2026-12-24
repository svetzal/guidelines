import { compiles, isOneOf, outputOf } from "./executables.ts";
import { judge, type Lack, lackOf, type Project, runsThat } from "./gate-verdict.ts";
import { isAbout, type Run } from "./gates.ts";
import { isRecord, parseJson } from "./json.ts";
import { packagesOf } from "./packages.ts";
import { readProgram } from "./programs.ts";
import { commandsOf } from "./shell.ts";
import { isSource } from "./test-files.ts";
import type { Tree } from "./tree.ts";
import { count, listed, notApplicable, type Question, type Verdict } from "./verdict.ts";
import type { System } from "./workflows.ts";

/** Whether the gates start what `bun build --compile` makes, and on which systems. */

type Executables = {
  /** The commands that compile, in the scripts of the project and in its gates. */
  readonly commands: readonly (readonly string[])[];
  readonly outputs: readonly string[];
  readonly builds: readonly Run[];
  /** The runs that start an executable, by whether a crash stops the gate. */
  readonly starts: { readonly counted: readonly Run[]; readonly lost: readonly Run[] };
};

/** craftsperson/typescript/bun-cli/smoke-test-compiled-executable */
export function checkSmokeTest(tree: Tree, project: Project): Verdict {
  const { commands, outputs, builds, starts } = executablesOf(tree, project);
  if (commands.length === 0)
    return notApplicable(
      { compile_commands: 0 },
      "no script of package.json and no gate runs `bun build --compile`",
    );
  const mentions = starts.counted.length > 0 ? [] : mentionsOf(tree, outputs);
  const isLacking = starts.counted.length === 0 && mentions.length === 0;
  const lacks: Lack[] = [
    ...(builds.length === 0 ? lackOf("no gate runs `bun build --compile`", []) : []),
    ...(isLacking
      ? lackOf(`no gate starts the executable that it makes (${listed(outputs)})`, starts.lost)
      : []),
  ];
  const question: Question = { places: mentions.map((where) => ({ where })), text: MENTIONED };
  return judge(project, {
    runs: [...builds, ...starts.counted],
    lacks,
    faults: [],
    notes: mentions.length === 0 ? [] : [`${MENTIONED} ${listed(mentions)}`],
    questions: lacks.length === 0 ? [question] : [],
    limit:
      "A check cannot tell whether the last run of the gate passed, or whether that run shows enough of the program.",
  });
}

const MENTIONED =
  "No gate starts the executable itself, and this code names it. Look whether a gate runs this code, and whether it starts the executable.";

/** craftsperson/typescript/bun-cli/preserve-cross-platform-execution */
export function checkPlatforms(tree: Tree, project: Project): Verdict {
  const { commands, starts, builds } = executablesOf(tree, project);
  const declared = systemsFor(tree, commands, builds);
  if (declared.length === 0)
    return notApplicable(
      { systems: [] },
      "no `bun build --compile` has a --target, and package.json has no `os`, so nothing says which systems the program is for",
    );
  const tried = new Set(starts.counted.flatMap(({ systems }) => systems ?? []));
  const missing = declared.filter((system) => !tried.has(system));
  const isUnknown = starts.counted.some(
    ({ origin, systems, effect }) =>
      (origin === "workflow" && systems === undefined) ||
      (origin === "hone" && declared.length === 1) ||
      (effect.kind === "maybe" && systems?.length !== 1),
  );
  const lacks =
    missing.length === 0 || isUnknown
      ? []
      : lackOf(
          `the program is built for ${declared.join(", ")}, and no gate starts the executable on ${missing.join(" or ")}`,
          [...starts.counted, ...starts.lost],
        );
  return judge(project, {
    runs: starts.counted,
    lacks,
    faults: [],
    notes: isUnknown
      ? [
          `${count(starts.counted.length, "run")} of the executable, and this check cannot tell on which system.`,
        ]
      : [],
    limit:
      "A check cannot tell whether those runs reach the code that depends on paths and commands of a system, and it does not look at the kinds of processor.",
  });
}

function executablesOf(tree: Tree, { gates, repository }: Project): Executables {
  const own = gates.runs.filter(({ folder }) => isAbout(repository, folder));
  const builds = own.filter(({ words, effect }) => compiles(words) && effect.kind !== "ignored");
  const inScripts = packagesOf(tree).all.flatMap(({ scripts }) => scripts.flatMap(compileCommands));
  const commands = [...inScripts, ...own.map(({ words }) => words).filter(compiles)];
  const outputs = [...new Set(commands.map(outputOf))];
  const starts = runsThat(gates, ({ words, folder }) => {
    const program = words.find((word) => !/^\w+=/.test(word)) ?? "";
    return isAbout(repository, folder) && isOneOf(program, outputs);
  });
  return { commands, outputs, builds, starts };
}

function compileCommands(script: string): (readonly string[])[] {
  try {
    return commandsOf(script, "", { stopsAtFailure: false, stopsInPipes: false }).flatMap(
      ({ words }) => {
        const program = readProgram(words);
        return program.kind === "tool" && compiles(program.words) ? [program.words] : [];
      },
    );
  } catch {
    return [];
  }
}

/** The code that names an executable with its folder, such as a test that starts it. */
function mentionsOf(tree: Tree, outputs: readonly string[]): string[] {
  const names = outputs.filter((output) => output.includes("/") && !output.includes("$"));
  if (names.length === 0) return [];
  return tree.files.filter(
    (path) => isSource(path) && names.some((name) => tree.read(path).includes(name)),
  );
}

const TARGETS: readonly [RegExp, System][] = [
  [/\bbun-linux-|^linux$/, "Linux"],
  [/\bbun-darwin-|^darwin$/, "macOS"],
  [/\bbun-windows-|^win32$/, "Windows"],
];

/** The systems that the program is for, from the targets of Bun and `os` in package.json. */
function systemsFor(
  tree: Tree,
  commands: readonly (readonly string[])[],
  builds: readonly Run[],
): System[] {
  const fromMatrix = builds
    .filter(({ words }) => words.some((word) => /--target.*\$\{\{|^\$\{\{ *matrix/.test(word)))
    .flatMap(({ matrix }) => matrix);
  const fromPackages = packagesOf(tree).all.flatMap(({ path }) => {
    const content = parseJson(tree.read(path));
    const systems = isRecord(content) ? content["os"] : undefined;
    return Array.isArray(systems) ? systems.filter((one) => typeof one === "string") : [];
  });
  const texts = [...commands.flat(), ...fromMatrix, ...fromPackages];
  return TARGETS.filter(([pattern]) => texts.some((text) => pattern.test(text))).map(
    ([, system]) => system,
  );
}
