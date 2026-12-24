import { readSyntax, type Syntax } from "./syntax.ts";
import { isConfig, isSource, isTestHelp, testFiles } from "./test-files.ts";
import type { Tree } from "./tree.ts";
import {
  count,
  listed,
  type Place,
  type Question,
  refuted,
  unproven,
  type Verdict,
} from "./verdict.ts";

/** What the checks that read the syntax have in common. */

/** Something that is wrong at these places, or that only a reader can settle there. */
export type Finding = Question;

export type Code = {
  readonly syntaxes: readonly Syntax[];
  /** The files that may be misread, so that nothing is found in them. */
  readonly unread: readonly Place[];
  readonly reasons: readonly string[];
};

/** Folders such as `test-support`, `testing` and `test_utils`. */
const HELPS_TESTS = /(?:^|\/)(?:testing|tests?[-_][^/]*|[^/]*[-_]tests?)\//;

/** The code that a project runs: no tests, no help for them and no settings of tools. */
export function productionFiles(tree: Tree): string[] {
  const tests = new Set(testFiles(tree).map(({ path }) => path));
  return tree.files.filter(
    (path) =>
      isSource(path) &&
      !tests.has(path) &&
      !isTestHelp(path) &&
      !HELPS_TESTS.test(path) &&
      !isConfig(path) &&
      !/\.(?:min|stories)\.\w+$/.test(path),
  );
}

/** Reads the files that hold what a check looks for. */
export function readCode(tree: Tree, paths: readonly string[], wanted: RegExp): Code {
  const all = paths.flatMap((path) => {
    const source = tree.read(path);
    return wanted.test(source) ? [readSyntax(path, source)] : [];
  });
  const doubted = all.flatMap(({ path, doubt }) => (doubt === undefined ? [] : [{ path, doubt }]));
  return {
    syntaxes: all.filter(({ doubt }) => doubt === undefined),
    unread: doubted.map(({ path, doubt }) => ({ where: path, line: doubt.line })),
    reasons: doubted.map(({ path, doubt }) => `${path}:${doubt.line} (${doubt.why})`),
  };
}

export const placeAt = (syntax: Syntax, index: number): Place => ({
  where: syntax.path,
  line: syntax.lineOf(index),
});

type Findings = {
  readonly signals: Verdict["signals"];
  readonly faults: readonly Finding[];
  readonly questions: readonly Finding[];
  readonly code: Code;
  /** What was looked at when nothing is wrong, and what a check cannot tell. */
  readonly clean: string;
  readonly limit: string;
};

export function judgeCode(findings: Findings): Verdict {
  const { code, clean, limit } = findings;
  const faults = findings.faults.filter(({ places }) => places.length > 0);
  const asked = findings.questions.filter(({ places }) => places.length > 0);
  const signals = {
    ...findings.signals,
    files_that_a_check_cannot_read: code.unread.map(({ where, line }) => ({ where, line })),
  };
  const unread =
    code.unread.length === 0
      ? []
      : [
          `This check cannot read ${count(code.unread.length, "file")} for certain, so it reports nothing from there: ${listed(code.reasons)}`,
        ];
  if (faults.length > 0)
    return refuted(
      signals,
      [...faults.map(described), ...unread],
      faults.flatMap(({ places }) => places),
    );
  const questions =
    code.unread.length === 0 ? asked : [...asked, { places: code.unread, text: UNREAD }];
  return unproven(signals, [clean, ...asked.map(described), ...unread, limit], questions);
}

const UNREAD =
  "This check cannot read this file for certain. Look there for what this intent asks.";

const described = ({ places, text }: Finding): string =>
  `${text} ${listed(places.map(({ where, line }) => `${where}:${line}`))}`;
