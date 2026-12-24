import { type Code, judgeCode, placeAt, productionFiles, readCode } from "./code-verdict.ts";
import {
  blockAround,
  type Call,
  callsOf,
  declaredBefore,
  fullName,
  importedNames,
  indexesIn,
  inside,
  isName,
  type Range,
  reads,
  type Syntax,
  textAt,
  topIndexes,
} from "./syntax.ts";
import type { Tree } from "./tree.ts";
import { notApplicable, type Place, type Verdict } from "./verdict.ts";

/** What happens to the programs that a program starts: when they stop, and how they end. */

/** How a program is started, by the full name of the call. */
const STARTS: ReadonlyMap<string, Pick<Start, "isSync" | "throws">> = new Map([
  ["Bun.spawn", { isSync: false, throws: false }],
  ["bun#spawn", { isSync: false, throws: false }],
  ["Bun.spawnSync", { isSync: true, throws: false }],
  ["bun#spawnSync", { isSync: true, throws: false }],
  ["child_process#spawn", { isSync: false, throws: false }],
  ["child_process#exec", { isSync: false, throws: false }],
  ["child_process#execFile", { isSync: false, throws: false }],
  ["child_process#spawnSync", { isSync: true, throws: false }],
  ["child_process#execSync", { isSync: true, throws: true }],
  ["child_process#execFileSync", { isSync: true, throws: true }],
]);

type Start = {
  readonly syntax: Syntax;
  readonly call: Call;
  readonly name: string;
  /** Whether the program waits here until the other one ends. */
  readonly isSync: boolean;
  /** Whether a bad exit status becomes an error by itself. */
  readonly throws: boolean;
  readonly options: Options;
};

const LIMIT_OF_FORM =
  "It does not follow a program that is started through a wrapper, a package or `Bun.$`.";

/** craftsperson/typescript/bun-cli/bound-subprocess-lifetime */
export function checkLifetimes(tree: Tree): Verdict {
  const { code, starts } = startsIn(tree);
  if (starts.length + code.unread.length === 0) return NOTHING_STARTED;
  const judged = starts.map((start) => ({ place: placeOf(start), bound: boundOf(start) }));
  const at = (bound: Bound): Place[] =>
    judged.filter((one) => one.bound === bound).map(({ place }) => place);
  return judgeCode({
    signals: { started: starts.length, without_a_limit: at("none").length },
    faults: [{ places: at("none"), text: UNBOUNDED }],
    questions: [
      { places: at("in a script"), text: BY_HAND },
      { places: at("unknown"), text: UNKNOWN },
      { places: at("by a person"), text: INTERACTIVE },
    ],
    code,
    clean: `${starts.length} place(s) start another program, and none is seen to wait for it without a limit`,
    limit: `A check cannot tell whether the time is a good one, or whether a program that is stopped is cleaned up. ${LIMIT_OF_FORM}`,
  });
}

const UNBOUNDED = "Nothing stops the program that is started here when it hangs.";
const UNKNOWN =
  "The code here does not show whether something stops this program when it hangs. Look whether it has a time limit.";
const BY_HAND =
  "Nothing stops the program that is started here when it hangs. The code is in a folder of scripts for the work on the project, so look whether that matters.";
const INTERACTIVE =
  "This program has the terminal or runs on by itself, so a person can be the one who ends it. Look whether it needs a time limit.";

/** craftsperson/typescript/bun-cli/check-subprocess-exit-status */
export function checkExitStatus(tree: Tree): Verdict {
  const { code, starts } = startsIn(tree);
  if (starts.length + code.unread.length === 0) return NOTHING_STARTED;
  const at = (wanted: Look): Place[] =>
    starts.filter((start) => lookOf(start) === wanted).map(placeOf);
  return judgeCode({
    signals: { started: starts.length, status_not_looked_at: at("never").length },
    faults: [{ places: at("never"), text: IGNORED }],
    questions: [{ places: at("apart"), text: APART }],
    code,
    clean: `${starts.length} place(s) start another program, and none is seen to pass over how it ends`,
    limit: `A check cannot tell whether the code does the right thing with a bad status, or whether an error is caught and forgotten. ${LIMIT_OF_FORM}`,
  });
}

const IGNORED =
  "The program that is started here can fail, and the code does not look at its status.";
const APART =
  "This program runs on by itself, and the code does not look at how it ends. Look whether that matters.";

const NOTHING_STARTED = notApplicable({ started: 0 }, "no code starts another program");

const placeOf = ({ syntax, call }: Start): Place => placeAt(syntax, call.start);

function startsIn(tree: Tree): { code: Code; starts: Start[] } {
  const code = readCode(tree, productionFiles(tree), /\b(?:spawn|exec)(?:File)?(?:Sync)?\b/);
  return { code, starts: code.syntaxes.flatMap(startsOf) };
}

function startsOf(syntax: Syntax): Start[] {
  const imported = new Map(importedNames(syntax));
  const promised = new Set<string>();
  // `const run = promisify(execFile)` fails for a bad status by itself.
  for (const call of callsOf(syntax)) {
    if (fullName(call.names, imported) !== "util#promisify") continue;
    const name = declaredBefore(syntax, call.start)?.name;
    const wrapped = call.args[0]?.[0] ?? -1;
    if (name === undefined) continue;
    imported.set(name, fullName(namesFrom(syntax, wrapped), imported));
    promised.add(name);
  }
  return callsOf(syntax).flatMap((call) => {
    const name = fullName(call.names, imported);
    const kind = STARTS.get(name);
    if (kind === undefined) return [];
    const throws = kind.throws || promised.has(call.names[0] ?? "");
    return [{ syntax, call, name, ...kind, throws, options: optionsOf(syntax, call, name) }];
  });
}

/** The names of `child.execFile` from its first token on. */
function namesFrom(syntax: Syntax, index: number): string[] {
  const names = [textAt(syntax, index)];
  for (let at = index; textAt(syntax, at + 1) === "."; at += 2) names.push(textAt(syntax, at + 2));
  return names;
}

// ---- Options

type Options = {
  readonly keys: ReadonlyMap<string, Range>;
  /** Whether the code shows all of them. */
  readonly isWhole: boolean;
};

/** The options of a call, from the object there or from a `const` of the same file. */
function optionsOf(syntax: Syntax, { args }: Call, name: string): Options {
  const isBun = /^[Bb]un/.test(name);
  const found = args.flatMap((arg, position): Options[] => {
    const [from, to] = arg;
    const text = textAt(syntax, from);
    if (text === "{") return [keysOf(syntax, from)];
    if (position === 0)
      return to - from === 1 && isBun && args.length === 1 && isWordAt(syntax, from)
        ? [HIDDEN]
        : [];
    if (text === "[" || isFunctionAt(syntax, arg)) return [];
    if (syntax.tokens[from]?.kind !== "word") return [];
    // The second argument is often the list of arguments, and then options come after it.
    const isList = position === 1 && !/^(?:Bun\.|bun#)|#exec(?:Sync)?$/.test(name);
    if (isList && (args.length > 2 || !/opt|config|setting/i.test(textAt(syntax, to - 1))))
      return [];
    return [to - from === 1 ? constantOf(syntax, text) : HIDDEN];
  });
  const isSpread = args.some(([from]) => textAt(syntax, from) === "...");
  return {
    keys: new Map(found.flatMap(({ keys }) => [...keys])),
    isWhole: !isSpread && found.every(({ isWhole }) => isWhole),
  };
}

const HIDDEN: Options = { keys: new Map(), isWhole: false };

const isWordAt = ({ tokens }: Syntax, index: number): boolean => tokens[index]?.kind === "word";

const isFunctionAt = (syntax: Syntax, range: Range): boolean =>
  textAt(syntax, range[0]) === "function" ||
  topIndexes(syntax, range).some((index) => textAt(syntax, index) === "=>");

function keysOf(syntax: Syntax, brace: number): Options {
  const keys = new Map<string, Range>();
  let isWhole = true;
  const range = inside(syntax, brace);
  const top = topIndexes(syntax, range);
  const commas = top.filter((index) => textAt(syntax, index) === ",");
  for (const from of [range[0], ...commas.map((index) => index + 1)]) {
    if (from >= range[1]) continue;
    const to = commas.find((index) => index > from) ?? range[1];
    if (textAt(syntax, from) !== "...")
      keys.set(textAt(syntax, from).replace(/["']/g, ""), [from, to]);
    else if (to - from === 2) {
      const spread = constantOf(syntax, textAt(syntax, from + 1));
      for (const [key, value] of spread.keys) keys.set(key, value);
      isWhole &&= spread.isWhole;
    } else isWhole = false;
  }
  return { keys, isWhole };
}

/** The object in `const name = { .. }`, wherever the file has it. */
function constantOf(syntax: Syntax, name: string): Options {
  const at = syntax.tokens.findIndex(
    (_, index) =>
      reads(syntax, index, "const", name) &&
      indexesIn([index + 2, index + 12]).some((one) => reads(syntax, one, "=", "{")),
  );
  if (at < 0) return HIDDEN;
  const equals = indexesIn([at + 2, at + 12]).find((one) => reads(syntax, one, "=", "{")) ?? at;
  return keysOf(syntax, equals + 1);
}

// ---- When it stops

type Bound = "limited" | "none" | "in a script" | "unknown" | "by a person";

/** Folders with scripts that a person or a gate starts, and that the program does not need. */
const SCRIPTS = /(?:^|\/)(?:scripts?|tools|tooling|bench(?:marks?)?|examples?)\//;

function boundOf(start: Start): Bound {
  const bound = boundInCode(start);
  return bound === "none" && SCRIPTS.test(start.syntax.path) ? "in a script" : bound;
}

function boundInCode({ syntax, call, options, isSync }: Start): Bound {
  if (["timeout", "signal"].some((key) => options.keys.has(key))) return "limited";
  if (isApart(syntax, options)) return "by a person";
  if (!options.isWhole) return "unknown";
  if (isSync) return "none";
  // Something else has to end it: a timer in this file, or whoever gets the process.
  const canEnd = syntax.tokens.some(
    ({ text, kind }, index) =>
      kind === "word" && /^(?:kill|abort|killed|setTimeout)$/.test(text) && index !== call.start,
  );
  if (canEnd) return "unknown";
  return isHandedOn(syntax, call) ? "unknown" : "none";
}

/** Whether the program gets the terminal, or goes on when this one ends. */
function isApart(syntax: Syntax, { keys }: Options): boolean {
  const inherits = ["stdio", "stdin"].some((key) => {
    const value = keys.get(key);
    return value !== undefined && indexesIn(value).some((at) => /inherit/.test(textAt(syntax, at)));
  });
  return inherits || keys.has("detached");
}

// ---- How it ends

type Look = "looked" | "never" | "apart";

const STATUS = /^(?:exitCode|exited|status|signalCode|success|error|signal|code)$/;

function lookOf({ syntax, call, throws, options, isSync }: Start): Look {
  if (throws || options.keys.has("onExit") || hasCallback(syntax, call)) return "looked";
  const isSeen = isSync ? seesResult(syntax, call) : seesProcess(syntax, call);
  if (isSeen) return "looked";
  return options.keys.has("detached") || isLetGo(syntax, call) ? "apart" : "never";
}

const hasCallback = (syntax: Syntax, { args }: Call): boolean =>
  args.some((arg) => isFunctionAt(syntax, arg));

/** Whether the code takes the status from what a call that waits gives back. */
function seesResult(syntax: Syntax, call: Call): boolean {
  if (isDropped(syntax, call)) return false;
  if (textAt(syntax, call.end) === ".") return STATUS.test(textAt(syntax, call.end + 1));
  const declared = declaredBefore(syntax, call.start);
  if (declared === undefined) return true;
  if (declared.name === undefined)
    return declared.keys.some((key) => STATUS.test(key) || key === "...");
  return usesOf(syntax, declared.name, call.end).some(
    (index) => isPassedOn(syntax, index) || STATUS.test(textAt(syntax, index + 2)),
  );
}

/** Whether the code waits for a process and takes its status, or hands it to other code. */
function seesProcess(syntax: Syntax, call: Call): boolean {
  if (textAt(syntax, call.end) === ".") {
    const isAwaited = textAt(syntax, call.start - 1) === "await";
    const member = textAt(syntax, call.end + 1);
    return !(isAwaited && member === "exited" && startsStatement(syntax, call.start - 1));
  }
  if (isDropped(syntax, call)) return false;
  const declared = declaredBefore(syntax, call.start);
  if (declared === undefined) return true;
  if (declared.name === undefined) return declared.keys.some((key) => STATUS.test(key));
  return usesOf(syntax, declared.name, call.end).some((index) => {
    if (isPassedOn(syntax, index)) return true;
    const member = textAt(syntax, index + 2);
    if (/^(?:on|once|addListener)$/.test(member))
      return /^["'](?:exit|close)["']$/.test(textAt(syntax, index + 4));
    if (!/^(?:exitCode|exited|signalCode)$/.test(member)) return false;
    // `await child.exited;` waits, and forgets the status that it gets.
    return !(textAt(syntax, index - 1) === "await" && startsStatement(syntax, index - 1));
  });
}

/** Whether nothing takes what a call gives back. */
const isDropped = (syntax: Syntax, { start, end }: Call): boolean =>
  startsStatement(syntax, textAt(syntax, start - 1) === "await" ? start - 1 : start) &&
  !/^[.?]/.test(textAt(syntax, end));

function startsStatement(syntax: Syntax, index: number): boolean {
  const before = textAt(syntax, index - 1);
  if (before === "" || /^(?:[;{}]|else|do|void)$/.test(before)) return true;
  // Without semicolons, a new line does it.
  const isNewLine = syntax.lineOf(index) > syntax.lineOf(index - 1);
  return isNewLine && /^(?:[)\]\w"'`]|[\w$]+)$/.test(before) && !/^(?:return|await)$/.test(before);
}

/** The process is told not to hold this program up. */
function isLetGo(syntax: Syntax, call: Call): boolean {
  if (reads(syntax, call.end, ".", "unref")) return true;
  const name = declaredBefore(syntax, call.start)?.name;
  return (
    name !== undefined &&
    usesOf(syntax, name, call.end).some((index) => textAt(syntax, index + 2) === "unref")
  );
}

/** Where a name is used, from this index up to the end of its block. */
const usesOf = (syntax: Syntax, name: string, from: number): number[] =>
  indexesIn([from, blockAround(syntax, from)[1]]).filter(
    (index) => textAt(syntax, index) === name && isName(syntax, index),
  );

/** Whether other code gets the whole value, and not only a part of it. */
const isPassedOn = (syntax: Syntax, index: number): boolean =>
  !/^\??\.$/.test(textAt(syntax, index + 1));

function isHandedOn(syntax: Syntax, call: Call): boolean {
  const declared = declaredBefore(syntax, call.start);
  if (declared?.name === undefined)
    return (
      !startsStatement(syntax, call.start) &&
      textAt(syntax, call.start - 1) !== "await" &&
      textAt(syntax, call.end) !== "."
    );
  return usesOf(syntax, declared.name, call.end).some((index) => isPassedOn(syntax, index));
}
