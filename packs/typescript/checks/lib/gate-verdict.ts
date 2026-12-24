import type { Gates, Run } from "./gates.ts";
import { isInside } from "./gates.ts";
import type { Repository } from "./repository.ts";
import { isSource } from "./test-files.ts";
import { pathFrom } from "./tree.ts";
import {
  count,
  listed,
  type Place,
  type Question,
  refuted,
  unproven,
  type Verdict,
} from "./verdict.ts";

/** What the checks of gates have in common. */

export type Project = { readonly repository: Repository; readonly gates: Gates };

/** What the gates lack, and the runs that come near it. */
export type Lack = { readonly text: string; readonly runs: readonly Run[] };
/** What is wrong whatever the gates run, such as a comment in the code. */
export type Fault = { readonly text: string; readonly places: readonly Place[] };

export type Findings = {
  /** The runs that do what is asked. */
  readonly runs: readonly Run[];
  readonly lacks: readonly Lack[];
  readonly faults: readonly Fault[];
  /** What a check cannot tell, for when it finds nothing wrong. */
  readonly limit: string;
  readonly notes?: readonly string[];
  readonly questions?: readonly Question[];
};

export function judge(project: Project, findings: Findings): Verdict {
  const { gates } = project;
  const { runs, lacks, faults, limit, notes = [], questions = [] } = findings;
  const signals = signalsOf(gates, runs);
  const lacking = [
    ...lacks.map(({ text }) => text),
    ...(lacks.length > 0 ? withoutGates(gates) : []),
  ];
  const isUnsure = lacks.length > 0 && gates.obstacles.length > 0;
  if (faults.length > 0 || (lacks.length > 0 && !isUnsure))
    return refuted(
      signals,
      [
        ...faults.map(({ text }) => text),
        ...lacking,
        ...(isUnsure ? [unread(gates)] : []),
        ...notes,
      ],
      [
        ...faults.flatMap(({ places }) => places),
        ...(lacks.length === 0 || isUnsure
          ? []
          : placesOf(
              project,
              lacks.flatMap((lack) => lack.runs),
            )),
      ],
    );
  if (isUnsure)
    return unproven(
      signals,
      [...lacking, unread(gates), ...notes],
      [
        { places: gates.obstacles.flatMap((one) => placeOf(project, one.source)), text: UNREAD },
        ...questions,
      ],
    );
  return unproven(signals, [...runs.map(describe), ...notes, limit], questions);
}

const UNREAD =
  "This check cannot follow what a gate starts here. Look whether that does what is asked.";

const withoutGates = ({ files }: Gates): string[] =>
  files.length > 0
    ? []
    : [
        "there is no .hone-gates.json and no workflow of GitHub, in this folder or in the repository around it",
      ];

function unread({ obstacles }: Gates): string {
  const first = [...Map.groupBy(obstacles, ({ what }) => what).values()].flatMap((all) =>
    all.slice(0, 1),
  );
  const names = first.map(({ source, what }) =>
    source.path === what ? what : `${what} (${at(source)})`,
  );
  const which = names.length === 1 ? "it does that" : "one of them does that";
  return `This check cannot follow ${count(names.length, "thing")} that the gates start, so it cannot tell whether ${which}: ${listed(names)}`;
}

function signalsOf(gates: Gates, runs: readonly Run[]): Verdict["signals"] {
  return {
    gate_files: gates.files,
    commands_of_gates: gates.runs.length,
    runs: runs.map(({ source, words, effect }) => ({
      gate: at(source),
      command: words.join(" "),
      a_failure_stops_the_gate:
        effect.kind === "stops" ? true : effect.kind === "ignored" ? false : null,
    })),
    cannot_be_followed: gates.obstacles.map(({ source, what }) => ({
      gate: at(source),
      command: what,
    })),
  };
}

const at = ({ path, line }: Run["source"]): string =>
  line === undefined ? path : `${path}:${line}`;

/** `ci.yml:12 runs "npm test"`, and what a reader has to know of it. */
export function describe({ source, shown, effect }: Run): string {
  return `${at(source)} runs ${shown}${effect.kind === "stops" ? "" : `, but ${effect.why}`}`;
}

/** A gate can be above the folder of the project, and a location cannot. */
function placeOf({ repository: { project } }: Project, { path, line }: Run["source"]): Place[] {
  if (!isInside(path, project)) return [];
  return [{ where: project === "" ? path : path.slice(project.length + 1), line }];
}

/** Where these runs are, or else the package.json, because a gate that is missing has no place. */
export function placesOf(project: Project, runs: readonly Run[]): Place[] {
  const places = runs.flatMap(({ source }) => placeOf(project, source));
  const { repository } = project;
  const hasPackage = repository.read(pathFrom(repository.project, "package.json")) !== undefined;
  return places.length > 0 || !hasPackage ? places : [{ where: "package.json" }];
}

/** The runs that a function picks, by whether a gate can fail because of them. */
export function runsThat(
  { runs }: Gates,
  isWanted: (run: Run) => boolean,
): { counted: Run[]; lost: Run[] } {
  const wanted = runs.filter(isWanted);
  return {
    counted: wanted.filter(({ effect }) => effect.kind !== "ignored"),
    lost: wanted.filter(({ effect }) => effect.kind === "ignored"),
  };
}

/** What is lacking when no run counts, with those that come near. */
export function lackOf(text: string, near: readonly Run[]): Lack[] {
  const shown = near.slice(0, 3).map(describe);
  return [{ text: [text, ...shown].join("; "), runs: near }];
}

/** Whether a command that is given these paths in this folder looks at code of the project. */
export function reaches(
  { project }: Repository,
  files: readonly string[],
  folder: string | undefined,
  paths: readonly string[],
): boolean {
  if (folder === undefined || paths.some((path) => /[$`]/.test(path))) return true;
  const sources = files.filter(isSource).map((path) => pathFrom(project, path));
  const given = paths.length === 0 ? [""] : paths.map((path) => path.replace(/[^/]*[*?{[].*$/, ""));
  return given
    .map((path) => pathFrom(folder, path))
    .some((path) => isInside(project, path) || sources.some((source) => isInside(source, path)));
}
