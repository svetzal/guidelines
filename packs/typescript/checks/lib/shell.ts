import { pathFrom } from "./tree.ts";

/**
 * Takes the script of a gate apart into commands, and says for each whether the script
 * fails when the command does. It knows what gates are written in, and not all of a shell.
 * A script that it cannot take apart is an error, so that a check can say it cannot tell.
 */

export type Effect =
  /** When the command fails, so does the script. */
  | { readonly kind: "stops" }
  /** A check cannot tell. */
  | { readonly kind: "maybe"; readonly why: string }
  /** The command can fail, and the script goes on or passes. */
  | { readonly kind: "ignored"; readonly why: string };

export type Command = {
  readonly words: readonly string[];
  /** The line in the script, counted from 0. */
  readonly line: number;
  /** Where it runs, or undefined when the script works that out. */
  readonly folder: string | undefined;
  readonly effect: Effect;
};

export type Shell = {
  /** As after `set -e`. */
  readonly stopsAtFailure: boolean;
  /** As after `set -o pipefail`. */
  readonly stopsInPipes: boolean;
};

export const STOPS: Effect = { kind: "stops" };
export const maybe = (why: string): Effect => ({ kind: "maybe", why });
export const ignored = (why: string): Effect => ({ kind: "ignored", why });

/** What becomes of a failure that has to pass both. */
export function both(outer: Effect, inner: Effect): Effect {
  if (outer.kind === "ignored" || inner.kind === "stops") return outer;
  return inner.kind === "ignored" || outer.kind === "stops" ? inner : outer;
}

export function commandsOf(script: string, folder: string, shell: Shell): Command[] {
  const tokens = tokensOf(script);
  const list = listUntil(tokens, () => false);
  if (tokens.length > 0) throw unreadable();
  const found: Command[] = [];
  walk(list, { script, found, folder, shell, outer: STOPS });
  return found;
}

const unreadable = (): Error => new Error("the script has a part that this check cannot read");

// --- Words and marks ---------------------------------------------------------------------

type Token =
  | {
      readonly kind: "word";
      readonly text: string;
      readonly line: number;
      readonly inner: string[];
    }
  /** The end of a line is the mark `;` too. */
  | { readonly kind: "mark"; readonly text: string; readonly line: number };

const MARK = /&&|\|\||;;&?|;&|\|&|[;&|()]/y;
const REDIRECT = /(?:&>>?|\d*(?:<<<|<<-?|<>|>>|>\||[<>]&?))/y;
const PART =
  /\$\{\{[\s\S]*?\}\}|\$\{[^}]*\}|\\[\s\S]|'[^']*'|[^\s\\'"`$;&|()<>]+|\$(?![({])|\$'(?:[^'\\]|\\[\s\S])*'/y;

function tokensOf(script: string): Token[] {
  const tokens: Token[] = [];
  /** The ends of the texts that commands read, which start on the next line. */
  const endings: string[] = [];
  let redirected = "";
  let at = 0;
  let line = 0;
  const take = (text: string): void => {
    at += text.length;
    line += text.split("\n").length - 1;
  };
  while (at < script.length) {
    const rest = script.slice(at);
    const space = /^(?:[ \t\r]|\\\r?\n)+/.exec(rest)?.[0] ?? /^#[^\n]*/.exec(rest)?.[0];
    if (space !== undefined) take(space);
    else if (rest.startsWith("\n")) {
      tokens.push({ kind: "mark", text: ";", line });
      take("\n");
      for (const ending of endings.splice(0)) take(textUntil(script.slice(at), ending));
    } else {
      const redirect = matchAt(REDIRECT, script, at);
      const mark = redirect === "" ? matchAt(MARK, script, at) : "";
      if (redirect !== "" && !script.startsWith("(", at + redirect.length)) {
        redirected = redirect;
        take(redirect);
      } else if (mark !== "") {
        tokens.push({ kind: "mark", text: mark, line });
        take(mark);
      } else {
        const word = wordAt(script, at + redirect.length);
        const start = line;
        take(redirect + word.raw);
        if (/<<-?$/.test(redirected) && redirected !== "<<<") endings.push(word.text);
        if (redirected === "" || word.inner.length > 0)
          tokens.push({ kind: "word", text: word.text, line: start, inner: word.inner });
        redirected = "";
      }
    }
  }
  if (redirected !== "" || endings.length > 0) throw unreadable();
  return tokens;
}

function textUntil(text: string, ending: string): string {
  const lines = text.split("\n");
  const end = lines.findIndex((line) => line.trim() === ending);
  if (end < 0) throw unreadable();
  return lines.slice(0, end + 1).join("\n");
}

function matchAt(pattern: RegExp, text: string, at: number): string {
  pattern.lastIndex = at;
  return pattern.exec(text)?.[0] ?? "";
}

type Word = { raw: string; text: string; inner: string[] };

/** One word, with what is quoted in it, and the scripts in its `$( )`. */
function wordAt(script: string, start: number): Word {
  const word: Word = { raw: "", text: "", inner: [] };
  const add = (raw: string, text: string): void => {
    word.raw += raw;
    word.text += text;
  };
  for (let isQuoted = false; ; ) {
    const at = start + word.raw.length;
    if (at >= script.length) {
      if (isQuoted) throw unreadable();
      return word;
    }
    const letter = script.charAt(at);
    if (letter === '"') {
      add('"', "");
      isQuoted = !isQuoted;
    } else if (
      letter === "`" ||
      script.startsWith("$(", at) ||
      (!isQuoted && opens(word, letter))
    ) {
      const inner = innerAt(script, at);
      if (isScript(word, inner)) word.inner.push(inner.replace(/^(?:\$?\(|`)|[)`]$/g, ""));
      add(inner, inner);
    } else if (isQuoted) {
      const part = /^(?:\$\{\{[\s\S]*?\}\}|\\[\s\S]|[^"\\`$]+|\$)/.exec(script.slice(at))?.[0];
      if (part === undefined) throw unreadable();
      add(part, part.replace(/^\\(["\\$`\n])$/, "$1"));
    } else {
      const part = matchAt(PART, script, at);
      if (part === "") {
        if (word.raw === "") throw unreadable();
        return word;
      }
      add(part, unquoted(part));
    }
  }
}

/** Not a sum such as `$((1 + 2))`, nor a list such as `names=(one two)`. */
const isScript = (word: Word, inner: string): boolean =>
  !inner.startsWith("$((") && (!inner.startsWith("(") || !word.raw.endsWith("="));

/** The `(` of a `<( )`, or of a list such as `names=( )`. */
const opens = (word: Word, letter: string): boolean =>
  letter === "(" && (word.raw === "" || word.raw.endsWith("="));

function unquoted(part: string): string {
  if (part.startsWith("'")) return part.slice(1, -1);
  if (part.startsWith("\\")) return part.slice(1).replace("\n", "");
  return part;
}

/** `$( )` or a pair of backticks, with the pairs of brackets inside it. */
function innerAt(script: string, start: number): string {
  if (script.charAt(start) === "`") {
    const end = script.indexOf("`", start + 1);
    if (end < 0) throw unreadable();
    return script.slice(start, end + 1);
  }
  let depth = 0;
  const parts = /'[^']*'|"(?:[^"\\]|\\[\s\S])*"|\\[\s\S]|[()]|[^'"\\()]+/g;
  parts.lastIndex = start;
  for (let part = parts.exec(script); part !== null; part = parts.exec(script)) {
    if (part[0] === "(") depth += 1;
    if (part[0] === ")") depth -= 1;
    if (depth === 0 && part[0] === ")") return script.slice(start, parts.lastIndex);
  }
  throw unreadable();
}

// --- Commands and lists ------------------------------------------------------------------

type Simple = {
  readonly kind: "simple";
  readonly words: readonly string[];
  readonly inner: readonly string[];
  readonly line: number;
};
type Group = { readonly kind: "group"; readonly isSubshell: boolean; readonly list: List };
/** What runs, how often it does, or what its failure means depends on something. */
type Block = { readonly kind: "block"; readonly why: string; readonly lists: readonly List[] };
type Part = Simple | Group | Block;
type Pipe = readonly Part[];
/** Pipes with `&&` or `||` before all but the first. */
type Chain = {
  readonly pipes: readonly Pipe[];
  readonly marks: readonly string[];
  readonly isBackground: boolean;
};
type List = readonly Chain[];

const isMark = (token: Token | undefined, ...texts: readonly string[]): boolean =>
  token?.kind === "mark" && texts.includes(token.text);
const isWord = (token: Token | undefined, ...texts: readonly string[]): boolean =>
  token?.kind === "word" && texts.includes(token.text);

function listUntil(tokens: Token[], isEnd: (token: Token) => boolean): List {
  const chains: Chain[] = [];
  while (tokens[0] !== undefined && !isEnd(tokens[0])) {
    if (isMark(tokens[0], ";")) tokens.shift();
    else chains.push(chainOf(tokens));
  }
  return chains;
}

function chainOf(tokens: Token[]): Chain {
  const pipes = [pipeOf(tokens)];
  const marks: string[] = [];
  while (isMark(tokens[0], "&&", "||")) {
    marks.push(tokens.shift()?.text ?? "");
    skipLines(tokens);
    pipes.push(pipeOf(tokens));
  }
  const isBackground = isMark(tokens[0], "&");
  if (isBackground) tokens.shift();
  return { pipes, marks, isBackground };
}

function pipeOf(tokens: Token[]): Pipe {
  const parts = [partOf(tokens)];
  while (isMark(tokens[0], "|", "|&")) {
    tokens.shift();
    skipLines(tokens);
    parts.push(partOf(tokens));
  }
  return parts;
}

function skipLines(tokens: Token[]): void {
  while (isMark(tokens[0], ";")) tokens.shift();
}

function expect(tokens: Token[], isWanted: (token: Token | undefined) => boolean): void {
  if (!isWanted(tokens.shift())) throw unreadable();
}

function partOf(tokens: Token[]): Part {
  const [first, second, third] = tokens;
  if (isMark(first, "(")) return groupOf(tokens, true, (token) => isMark(token, ")"));
  if (isWord(first, "{")) return groupOf(tokens, false, (token) => isWord(token, "}"));
  if (first?.kind !== "word") throw unreadable();
  if (first.text === "!") {
    tokens.shift();
    return block("after `!`", [[{ pipes: [[partOf(tokens)]], marks: [], isBackground: false }]]);
  }
  if (first.text === "function" || (isMark(second, "(") && isMark(third, ")")))
    return functionOf(tokens);
  if (first.text === "if") return ifOf(tokens);
  if (["for", "while", "until", "select"].includes(first.text)) return loopOf(tokens, first.text);
  if (first.text === "case") return caseOf(tokens);
  if (["then", "do", "else", "elif", "fi", "done", "esac", "}"].includes(first.text))
    throw unreadable();
  return simpleOf(tokens, first.line);
}

const block = (why: string, lists: readonly List[]): Block => ({ kind: "block", why, lists });

function groupOf(
  tokens: Token[],
  isSubshell: boolean,
  isEnd: (token: Token | undefined) => boolean,
): Group {
  tokens.shift();
  const list = listUntil(tokens, isEnd);
  expect(tokens, isEnd);
  return { kind: "group", isSubshell, list };
}

function functionOf(tokens: Token[]): Block {
  if (isWord(tokens[0], "function")) tokens.shift();
  tokens.shift();
  while (isMark(tokens[0], "(", ")", ";")) tokens.shift();
  return block("inside a function", [
    [{ pipes: [[partOf(tokens)]], marks: [], isBackground: false }],
  ]);
}

function ifOf(tokens: Token[]): Block {
  const lists: List[] = [];
  const isEnd = (token: Token | undefined): boolean => isWord(token, "then", "elif", "else", "fi");
  while (!isWord(tokens[0], "fi")) {
    expect(tokens, (token) => isWord(token, "if", "then", "elif", "else"));
    lists.push(listUntil(tokens, isEnd));
  }
  tokens.shift();
  return block("inside `if`", lists);
}

function loopOf(tokens: Token[], keyword: string): Block {
  tokens.shift();
  const isDo = (token: Token | undefined): boolean => isWord(token, "do");
  const isDone = (token: Token | undefined): boolean => isWord(token, "done");
  const head = keyword === "for" || keyword === "select" ? [] : [listUntil(tokens, isDo)];
  while (tokens.length > 0 && !isDo(tokens[0])) tokens.shift();
  expect(tokens, isDo);
  const body = listUntil(tokens, isDone);
  expect(tokens, isDone);
  return block("inside a loop", [...head, body]);
}

function caseOf(tokens: Token[]): Block {
  while (tokens.length > 0 && !isWord(tokens[0], "in")) tokens.shift();
  tokens.shift();
  skipLines(tokens);
  const lists: List[] = [];
  while (!isWord(tokens[0], "esac")) {
    while (tokens.length > 0 && !isMark(tokens[0], ")")) tokens.shift();
    expect(tokens, (token) => isMark(token, ")"));
    lists.push(
      listUntil(tokens, (token) => isMark(token, ";;", ";&", ";;&") || isWord(token, "esac")),
    );
    if (!isWord(tokens[0], "esac")) tokens.shift();
    skipLines(tokens);
  }
  tokens.shift();
  return block("inside `case`", lists);
}

function simpleOf(tokens: Token[], line: number): Simple {
  const words: string[] = [];
  const inner: string[] = [];
  const isTest = isWord(tokens[0], "[[");
  let isOpen = isTest;
  while (tokens[0] !== undefined && (isOpen || tokens[0].kind === "word")) {
    const token = tokens.shift();
    if (token === undefined) break;
    words.push(token.text);
    if (token.kind === "word") inner.push(...token.inner);
    if (isTest && token.text === "]]") isOpen = false;
  }
  if (isOpen) throw unreadable();
  return { kind: "simple", words, inner, line };
}

// --- What becomes of a failure -----------------------------------------------------------

type State = {
  readonly script: string;
  readonly found: Command[];
  readonly outer: Effect;
  folder: string | undefined;
  shell: Shell;
};

function walk(list: List, state: State): void {
  list.forEach((chain, index) => {
    chain.pipes.forEach((pipe, place) => {
      const isLastList = index === list.length - 1;
      const inChain = effectInChain(chain, place, isLastList, state);
      pipe.forEach((part, inPipe) => {
        const inner = effectInPipe(inPipe < pipe.length - 1, state.shell);
        walkPart(part, both(both(state.outer, inChain), inner), state, pipe.length > 1);
      });
    });
  });
}

function effectInChain(chain: Chain, place: number, isLastList: boolean, state: State): Effect {
  const rest = chain.pipes.slice(place + 1);
  if (chain.isBackground)
    return /(?:^|[\s;])wait\b/.test(state.script)
      ? maybe("in the background")
      : ignored("it runs in the background");
  const other = rest.find((_, index) => chain.marks[place + index] === "||");
  if (other !== undefined) return effectBefore(other);
  if (isLastList || (state.shell.stopsAtFailure && rest.length === 0)) return STOPS;
  if (/\$\?|\$\{?PIPESTATUS/.test(state.script)) return maybe("the script looks at `$?`");
  return ignored("another command after it decides whether the script passes");
}

/** What follows `||` decides. */
function effectBefore(other: Pipe): Effect {
  const ends = endOf(other);
  if (ends === "fails") return STOPS;
  if (ends === "passes") return ignored("what follows `||` hides its failure");
  return maybe("another command follows `||`");
}

function endOf(pipe: Pipe): "fails" | "passes" | "unknown" {
  const part = pipe.at(-1);
  if (part?.kind === "group") {
    const last = part.list.at(-1)?.pipes.at(-1);
    return last === undefined ? "unknown" : endOf(last);
  }
  if (part?.kind !== "simple") return "unknown";
  const [name = "", argument = ""] = part.words;
  if (name === "false" || (/^(?:exit|return)$/.test(name) && /^[1-9]\d*$/.test(argument)))
    return "fails";
  if (/^(?:exit|return)$/.test(name)) return argument === "0" ? "passes" : "unknown";
  return /^(?:true|:|echo|printf)$/.test(name) ? "passes" : "unknown";
}

function effectInPipe(isBeforeLast: boolean, shell: Shell): Effect {
  if (!isBeforeLast || shell.stopsInPipes) return STOPS;
  return ignored("the last command of the pipe decides");
}

function walkPart(part: Part, effect: Effect, state: State, isPiped: boolean): void {
  if (part.kind === "simple") {
    walkSimple(part, effect, state);
    return;
  }
  if (part.kind === "group") {
    const inside: State = { ...state, outer: effect };
    walk(part.list, inside);
    if (!part.isSubshell && !isPiped)
      Object.assign(state, { folder: inside.folder, shell: inside.shell });
    return;
  }
  for (const list of part.lists) {
    const inside: State = { ...state, outer: both(state.outer, maybe(part.why)) };
    walk(list, inside);
    if (inside.folder !== state.folder) state.folder = undefined;
  }
}

function walkSimple({ words, inner, line }: Simple, effect: Effect, state: State): void {
  for (const script of inner)
    for (const command of commandsOf(script, state.folder ?? "", state.shell))
      state.found.push({
        ...command,
        line: line + command.line,
        folder: state.folder === undefined ? undefined : command.folder,
        effect: both(effect, both(maybe("inside `$( )`"), command.effect)),
      });
  state.found.push({ words, line, folder: state.folder, effect });
  const [name, ...options] = words;
  if (name === "cd" || name === "pushd") state.folder = folderAfter(state.folder, options);
  if (name === "popd") state.folder = undefined;
  if (name === "set") state.shell = shellAfter(state.shell, options);
}

function folderAfter(folder: string | undefined, options: readonly string[]): string | undefined {
  const [target] = options.filter((option) => !option.startsWith("-"));
  if (folder === undefined || target === undefined || /^[/~]|[$`*]/.test(target)) return undefined;
  return pathFrom(folder, target);
}

function shellAfter(shell: Shell, options: readonly string[]): Shell {
  const text = options.join(" ");
  const isSet = (letter: string, before: boolean): boolean => {
    if (new RegExp(`(?:^|\\s)-[a-z]*${letter}`).test(text)) return true;
    return new RegExp(`(?:^|\\s)\\+[a-z]*${letter}`).test(text) ? false : before;
  };
  const isPipefail = text.includes("pipefail") ? !text.includes("+o pipefail") : shell.stopsInPipes;
  return {
    stopsAtFailure: isSet("e", shell.stopsAtFailure) || /-o errexit/.test(text),
    stopsInPipes: isPipefail,
  };
}
