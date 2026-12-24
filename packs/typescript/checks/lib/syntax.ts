import { stringValue } from "./source-text.ts";
import { canHoldJsx, type Token, tokenize } from "./tokens.ts";

/**
 * What a check needs of the syntax of one file: its calls, its types, its imports and the
 * functions at its top. All of it comes from the tokens, by their index.
 */
export type Syntax = {
  readonly path: string;
  readonly tokens: readonly Token[];
  /** The bracket, template or element that each token is directly in, or -1. */
  readonly outer: readonly number[];
  /** Why the tokens can be wrong, or undefined when nothing says so. */
  readonly doubt: { readonly line: number; readonly why: string } | undefined;
  readonly lineOf: (index: number) => number;
};

/** The tokens from the first index up to the second, which is not included. */
export type Range = readonly [from: number, to: number];

export function readSyntax(path: string, source: string): Syntax {
  const { tokens, doubts } = tokenize(source, canHoldJsx(path));
  const lineAt = (at: number): number => source.slice(0, at).split("\n").length;
  const doubt = doubts[0];
  return {
    path,
    tokens,
    outer: outerOf(tokens),
    doubt: doubt === undefined ? undefined : { line: lineAt(doubt.at), why: doubt.why },
    lineOf: (index) => lineAt(tokens[index]?.at ?? source.length),
  };
}

function outerOf(tokens: readonly Token[]): number[] {
  const open: number[] = [];
  return tokens.map(({ partner }, index) => {
    if (partner >= 0 && partner < index && open.at(-1) === partner) open.pop();
    const outer = open.at(-1) ?? -1;
    if (partner > index) open.push(index);
    return outer;
  });
}

export const textAt = ({ tokens }: Syntax, index: number): string => tokens[index]?.text ?? "";

/** Whether the tokens from here on have these texts. */
export const reads = (syntax: Syntax, index: number, ...texts: readonly string[]): boolean =>
  texts.every((text, offset) => textAt(syntax, index + offset) === text);

export const isWord = ({ tokens }: Syntax, index: number): boolean =>
  tokens[index]?.kind === "word";

const isDot = (text: string): boolean => text === "." || text === "?.";

/** Whether a word here is a name of its own, and not one behind a dot or a key. */
export const isName = (syntax: Syntax, index: number): boolean =>
  isWord(syntax, index) && !isDot(textAt(syntax, index - 1));

/** The index behind the bracket, template or element that starts here, or the next one. */
export function after({ tokens }: Syntax, index: number): number {
  const partner = tokens[index]?.partner ?? -1;
  return Math.max(partner, index) + 1;
}

/** The index before the bracket, template or element that ends here, or the one before. */
function previous({ tokens }: Syntax, index: number): number {
  const partner = tokens[index]?.partner ?? -1;
  return (partner >= 0 ? Math.min(partner, index) : index) - 1;
}

export function indexesIn([from, to]: Range): number[] {
  return Array.from({ length: Math.max(0, to - from) }, (_, offset) => from + offset);
}

/** The indexes that are not in a bracket inside the range. */
export function topIndexes(syntax: Syntax, [from, to]: Range): number[] {
  const found: number[] = [];
  for (let index = from; index < to; index = after(syntax, index)) found.push(index);
  return found;
}

/** The parts between the commas. */
export function partsOf(syntax: Syntax, range: Range): Range[] {
  const commas = topIndexes(syntax, range).filter((index) => textAt(syntax, index) === ",");
  const starts = [range[0], ...commas.map((index) => index + 1)];
  return starts
    .map((from, at): Range => [from, commas[at] ?? range[1]])
    .filter(([from, to]) => to > from);
}

/** What is inside the bracket that starts here. */
export const inside = ({ tokens }: Syntax, open: number): Range => [
  open + 1,
  Math.max(open + 1, tokens[open]?.partner ?? 0),
];

/** The block that a name at this index can be used in: up to the brace that closes it. */
export function blockAround(syntax: Syntax, index: number): Range {
  let open = syntax.outer[index] ?? -1;
  while (open >= 0 && textAt(syntax, open) !== "{") open = syntax.outer[open] ?? -1;
  return open < 0 ? [0, syntax.tokens.length] : inside(syntax, open);
}

// ---- Calls

export type Call = {
  /** The names of what is called, such as `["Bun", "spawn"]`. Empty for what has no name. */
  readonly names: readonly string[];
  /** Where the names start, or the last of them when a value comes before it. */
  readonly start: number;
  readonly open: number;
  /** The index behind the closing parenthesis. */
  readonly end: number;
  readonly args: readonly Range[];
  readonly typeArgs: Range | undefined;
};

const NO_CALL =
  /^(?:async|await|case|catch|constructor|delete|do|else|for|function|if|import|in|instanceof|new|of|return|super|switch|throw|typeof|void|while|with|yield)$/;
const BEFORE_METHOD =
  /^(?:[{};,*]|abstract|async|declare|get|override|private|protected|public|readonly|set|static)$/;

/** The calls of a function by its name, in the order of the text. */
export function callsOf(syntax: Syntax): Call[] {
  return syntax.tokens.flatMap((token, last) => {
    if (token.kind !== "word") return [];
    const typeArgs = typeArgumentsAt(syntax, last + 1);
    let open = typeArgs === undefined ? last + 1 : typeArgs[1] + 1;
    if (textAt(syntax, open) === "?.") open++;
    if (textAt(syntax, open) !== "(") return [];
    const { names, start } = namesUpTo(syntax, last);
    const end = after(syntax, open);
    if (names.length === 1 && (NO_CALL.test(token.text) || isDeclared(syntax, start, end)))
      return [];
    if (textAt(syntax, start - 1) === "new") return [];
    return [{ names, start, open, end, args: partsOf(syntax, inside(syntax, open)), typeArgs }];
  });
}

/** `function name(..)`, and a method `name(..) {` or `name(..): Type`. */
function isDeclared(syntax: Syntax, start: number, end: number): boolean {
  const [before, next] = [textAt(syntax, start - 1), textAt(syntax, end)];
  if (before === "function" || next === "{") return true;
  if (before === "*" && textAt(syntax, start - 2) === "function") return true;
  return next === ":" && (before === "" || BEFORE_METHOD.test(before));
}

/** The names before and with this one: `a.b.c`. Behind another value, only those after it. */
function namesUpTo(syntax: Syntax, last: number): { names: string[]; start: number } {
  const names = [textAt(syntax, last)];
  let start = last;
  while (isDot(textAt(syntax, start - 1))) {
    if (!isWord(syntax, start - 2)) return { names: ["", ...names], start };
    start -= 2;
    names.unshift(textAt(syntax, start));
  }
  return { names, start };
}

/** Where the value starts that ends just before this index, as in `(await call()).name`. */
export function startOfValue(syntax: Syntax, end: number): number {
  let start = end;
  for (;;) {
    const partner = syntax.tokens[start - 1]?.partner ?? -1;
    if (partner >= 0 && partner < start) start = partner;
    else start -= 1;
    const before = start - 1;
    if (isDot(textAt(syntax, before))) start = before;
    else if (!/^[([]$/.test(textAt(syntax, start)) || !endsValue(syntax, before)) return start;
  }
}

const endsValue = (syntax: Syntax, index: number): boolean =>
  /^[)\]!]$/.test(textAt(syntax, index)) ||
  (isWord(syntax, index) && !NO_CALL.test(textAt(syntax, index)));

/** Whether the value of a range is made of the one that goes from `start` to `end`. */
export function withoutParentheses(syntax: Syntax, [start, end]: Range): Range {
  const isAround =
    textAt(syntax, start - 1) === "(" &&
    syntax.tokens[start - 1]?.partner === end &&
    !endsValue(syntax, start - 2);
  return isAround ? withoutParentheses(syntax, [start - 1, end + 1]) : [start, end];
}

// ---- Types

/** The types between `<` and `>` here, when a call can follow. */
function typeArgumentsAt(syntax: Syntax, index: number): Range | undefined {
  const end = textAt(syntax, index) === "<" ? endOfAngles(syntax, index) : undefined;
  return end === undefined ? undefined : [index + 1, end - 1];
}

/** The index behind the `>` for the `<` here. */
export function endOfAngles(syntax: Syntax, index: number): number | undefined {
  let at = index + 1;
  while (textAt(syntax, at) !== ">") {
    const end = endOfType(syntax, at);
    if (end === undefined) return undefined;
    at = end;
    if (textAt(syntax, at) === "=") at = endOfType(syntax, at + 1) ?? at;
    if (textAt(syntax, at) === ",") at++;
    else if (textAt(syntax, at) !== ">") return undefined;
  }
  return at + 1;
}

const TYPE_PREFIX = /^(?:abstract|asserts|const|infer|keyof|new|readonly|typeof|unique|-|\||&)$/;

/** The index behind the type that starts here, or undefined when there is none. */
export function endOfType(syntax: Syntax, index: number): number | undefined {
  let at = index;
  while (TYPE_PREFIX.test(textAt(syntax, at)) && !/^[>,);]$/.test(textAt(syntax, at + 1))) at++;
  const end = endOfOneType(syntax, at);
  if (end === undefined) return undefined;
  at = end;
  const next = textAt(syntax, at);
  if (next === "|" || next === "&" || next === "is") return endOfType(syntax, at + 1);
  if (next !== "extends") return at;
  const limit = endOfType(syntax, at + 1);
  if (limit === undefined || textAt(syntax, limit) !== "?") return limit;
  const one = endOfType(syntax, limit + 1);
  return one === undefined ? undefined : endOfType(syntax, one + 1);
}

function endOfOneType(syntax: Syntax, index: number): number | undefined {
  const token = syntax.tokens[index];
  if (token === undefined) return undefined;
  const isImport = token.text === "import" && textAt(syntax, index + 1) === "(";
  let at = after(syntax, isImport ? index + 1 : index);
  if (token.text === "<") {
    const params = endOfAngles(syntax, index);
    return params === undefined ? undefined : endOfOneType(syntax, params);
  }
  if (token.text === "(" && textAt(syntax, at) === "=>") return endOfType(syntax, at + 1);
  if (token.kind === "punct" && !/^[([{]$/.test(token.text)) return undefined;
  while (isDot(textAt(syntax, at))) at += 2;
  if (textAt(syntax, at) === "<") at = endOfAngles(syntax, at) ?? at;
  while (textAt(syntax, at) === "[" && isOnLineBefore(syntax, at)) at = after(syntax, at);
  return at;
}

/** Whether nothing but blanks of the same line is before this token. */
const isOnLineBefore = (syntax: Syntax, index: number): boolean =>
  syntax.lineOf(index) === syntax.lineOf(index - 1);

// ---- Imports

/**
 * The names that a file takes from other modules, with what they stand for:
 * `node:child_process#spawn`, or `node:child_process` for the module itself.
 */
export function importedNames(syntax: Syntax): ReadonlyMap<string, string> {
  const found = new Map<string, string>();
  for (const [index, token] of syntax.tokens.entries()) {
    if (token.text === "from" && syntax.tokens[index + 1]?.kind === "string")
      addImports(syntax, index, moduleAt(syntax, index + 1), found);
    const loads = token.text === "require" || token.text === "import";
    if (loads && isName(syntax, index) && textAt(syntax, index + 1) === "(")
      addLoaded(syntax, index, moduleAt(syntax, index + 2), found);
  }
  return found;
}

const moduleAt = ({ tokens }: Syntax, index: number): string =>
  stringValue(tokens[index]?.text ?? "").replace(/^node:/, "");

function addImports(
  syntax: Syntax,
  from: number,
  module: string,
  found: Map<string, string>,
): void {
  let start = from - 1;
  const partner = syntax.tokens[start]?.partner ?? -1;
  if (partner >= 0 && textAt(syntax, partner) === "{") {
    addNames(syntax, inside(syntax, partner), "as", module, found);
    start = partner - 1;
    if (textAt(syntax, start) === ",") start--;
  }
  if (isWord(syntax, start) && !/^(?:import|export|type)$/.test(textAt(syntax, start)))
    found.set(textAt(syntax, start), module);
}

/** `const name = require("..")`, `const { name } = await import("..")` and the like. */
function addLoaded(syntax: Syntax, call: number, module: string, found: Map<string, string>): void {
  let equals = call - 1;
  if (textAt(syntax, equals) === "await") equals--;
  if (textAt(syntax, equals) !== "=") return;
  const partner = syntax.tokens[equals - 1]?.partner ?? -1;
  if (partner >= 0) addNames(syntax, inside(syntax, partner), ":", module, found);
  else found.set(textAt(syntax, equals - 1), module);
}

function addNames(
  syntax: Syntax,
  range: Range,
  renames: string,
  module: string,
  found: Map<string, string>,
): void {
  for (const [from, to] of partsOf(syntax, range)) {
    const start = textAt(syntax, from) === "type" && to - from > 1 ? from + 1 : from;
    const local = textAt(syntax, start + 1) === renames ? start + 2 : start;
    found.set(textAt(syntax, local), `${module}#${textAt(syntax, start)}`);
  }
}

/** `child_process#spawn` for `cp.spawn`, and `Bun.spawn` for what is not imported. */
export function fullName(names: readonly string[], imported: ReadonlyMap<string, string>): string {
  const [first = "", ...rest] = names.at(0) === "globalThis" ? names.slice(1) : names;
  const from = imported.get(first);
  if (from === undefined) return [first, ...rest].join(".");
  const path = from.includes("#")
    ? [from, ...rest]
    : [`${from}#${rest[0] ?? ""}`, ...rest.slice(1)];
  return path.join(".");
}

// ---- Declarations

/** A `const`, `let` or `var` with one name and a value, or with a pattern. */
export type Declared = {
  /** The name, or undefined for a pattern such as `{ status }`. */
  readonly name: string | undefined;
  /** The names that a pattern takes, by their key. */
  readonly keys: readonly string[];
  readonly at: number;
  readonly type: Range | undefined;
};

/** What the value that starts at this index is put in, when a declaration does that. */
export function declaredBefore(syntax: Syntax, value: number): Declared | undefined {
  const equals = value - 1;
  if (textAt(syntax, equals) !== "=") return undefined;
  for (let at = equals - 1; at >= 0; at = previous(syntax, at)) {
    if (syntax.outer[at] !== syntax.outer[equals]) return undefined;
    if (/^(?:;|=)$/.test(textAt(syntax, at))) return undefined;
    if (!/^(?:const|let|var|using)$/.test(textAt(syntax, at))) continue;
    const target = at + 1;
    const next = after(syntax, target);
    const type: Range | undefined =
      textAt(syntax, next) === ":" ? [next + 1, endOfType(syntax, next + 1) ?? equals] : undefined;
    if ((type?.[1] ?? next) !== equals) return undefined;
    const isPattern = /^[{[]$/.test(textAt(syntax, target));
    const parts = isPattern ? partsOf(syntax, inside(syntax, target)) : [];
    const keys = parts.map(([from]) => textAt(syntax, from));
    return { name: isPattern ? undefined : textAt(syntax, target), keys, at: target, type };
  }
  return undefined;
}

// ---- Functions at the top of a file

export type NamedFunction = {
  readonly name: string;
  readonly at: number;
  readonly isExported: boolean;
  /** `const name: Type = ..`, or a wrapper with types: `memo<Props>(..)`. */
  readonly hasTypeOfItsOwn: boolean;
  readonly params: readonly Range[];
  readonly returns: Range | undefined;
  readonly body: Range;
  readonly isBlock: boolean;
};

export function functionsAtTop(syntax: Syntax): NamedFunction[] {
  const exported = exportedNames(syntax);
  return syntax.tokens.flatMap((token, index) => {
    if (syntax.outer[index] !== -1 || token.kind !== "word") return [];
    const isFunction = token.text === "function";
    if (!isFunction && token.text !== "const") return [];
    const at = textAt(syntax, index + 1) === "*" ? index + 2 : index + 1;
    const name = textAt(syntax, at);
    if (!isWord(syntax, at)) return [];
    const found = isFunction ? functionFrom(syntax, at + 1) : valueOfConst(syntax, at + 1);
    if (found === undefined) return [];
    const isExported = isBehindExport(syntax, index) || exported.has(name);
    const hasTypeOfItsOwn = isFunction && hasOverloads(syntax, name);
    return [{ hasTypeOfItsOwn, ...found, name, at, isExported }];
  });
}

/** Whoever calls a function with overloads sees their types, and not those of its body. */
const hasOverloads = (syntax: Syntax, name: string): boolean =>
  syntax.tokens.filter((_, index) => reads(syntax, index, "function", name)).length > 1;

function isBehindExport(syntax: Syntax, index: number): boolean {
  let before = index - 1;
  while (/^(?:async|default)$/.test(textAt(syntax, before))) before--;
  return textAt(syntax, before) === "export";
}

/** The names in `export { one, two }` and `export default name`. */
function exportedNames(syntax: Syntax): ReadonlySet<string> {
  return new Set(
    syntax.tokens.flatMap(({ text }, index) => {
      if (text !== "export") return [];
      if (textAt(syntax, index + 1) === "default") return [textAt(syntax, index + 2)];
      if (textAt(syntax, index + 1) !== "{") return [];
      return partsOf(syntax, inside(syntax, index + 1)).map(([from]) => textAt(syntax, from));
    }),
  );
}

type Shape = Pick<NamedFunction, "params" | "returns" | "body" | "isBlock"> & {
  readonly hasTypeOfItsOwn?: boolean;
};

/** The function that a `const` has as its value. The index is behind its name. */
function valueOfConst(syntax: Syntax, index: number): Shape | undefined {
  const isTyped = textAt(syntax, index) === ":";
  const equals = isTyped ? endOfType(syntax, index + 1) : index;
  if (equals === undefined || textAt(syntax, equals) !== "=") return undefined;
  const shape = functionValue(syntax, equals + 1);
  if (shape === undefined) return undefined;
  return { ...shape, hasTypeOfItsOwn: isTyped || shape.hasTypeOfItsOwn === true };
}

/** An arrow function, `function (..) {}`, or one of these in `memo(..)` or `forwardRef(..)`. */
function functionValue(syntax: Syntax, index: number): Shape | undefined {
  const start = textAt(syntax, index) === "async" ? index + 1 : index;
  if (textAt(syntax, start) === "function") {
    const isNamed = isWord(syntax, start + 1);
    return functionFrom(syntax, isNamed ? start + 2 : start + 1);
  }
  const shape = functionFrom(syntax, start);
  if (shape !== undefined) return shape;
  const wrapper = /^(?:React\.)?(?:memo|forwardRef|observer)$/;
  const isBehindReact = isDot(textAt(syntax, start + 1));
  const last = isBehindReact ? start + 2 : start;
  const name = isBehindReact ? `React.${textAt(syntax, last)}` : textAt(syntax, last);
  if (!wrapper.test(name)) return undefined;
  const typeArgs = typeArgumentsAt(syntax, last + 1);
  const open = typeArgs === undefined ? last + 1 : typeArgs[1] + 1;
  if (textAt(syntax, open) !== "(") return undefined;
  const wrapped = functionValue(syntax, open + 1);
  return (
    wrapped && {
      ...wrapped,
      hasTypeOfItsOwn: typeArgs !== undefined || wrapped.hasTypeOfItsOwn === true,
    }
  );
}

/** From the type parameters or the parameters on: `(..): Type {` or `(..): Type =>`. */
function functionFrom(syntax: Syntax, index: number): Shape | undefined {
  if (isWord(syntax, index) && textAt(syntax, index + 1) === "=>")
    return withBody(syntax, [[index, index + 1]], undefined, index + 1);
  const open = textAt(syntax, index) === "<" ? endOfAngles(syntax, index) : index;
  if (open === undefined || textAt(syntax, open) !== "(") return undefined;
  const params = partsOf(syntax, inside(syntax, open));
  const colon = after(syntax, open);
  if (textAt(syntax, colon) !== ":") return withBody(syntax, params, undefined, colon);
  const end = endOfType(syntax, colon + 1);
  return end === undefined ? undefined : withBody(syntax, params, [colon + 1, end], end);
}

function withBody(
  syntax: Syntax,
  params: readonly Range[],
  returns: Range | undefined,
  index: number,
): Shape | undefined {
  const isArrow = textAt(syntax, index) === "=>";
  const start = isArrow ? index + 1 : index;
  if (textAt(syntax, start) === "{")
    return { params, returns, body: inside(syntax, start), isBlock: true };
  if (!isArrow) return undefined;
  return { params, returns, body: [start, endOfStatement(syntax, start)], isBlock: false };
}

/** The end of the value that starts here: up to `;`, or a line that starts something else. */
function endOfStatement(syntax: Syntax, start: number): number {
  const next = topIndexes(syntax, [start, syntax.tokens.length]).find(
    (index) =>
      index > start &&
      (/^[;,)]$/.test(textAt(syntax, index)) ||
        /^(?:const|let|export|function|import|class|interface|type)$/.test(textAt(syntax, index))),
  );
  return next ?? syntax.tokens.length;
}

/** Where the values start that a function gives back, without the functions inside it. */
export function returnedValues(syntax: Syntax, { body, isBlock }: NamedFunction): number[] {
  if (!isBlock) return [body[0]];
  const returns = indexesIn(body).filter(
    (index) =>
      textAt(syntax, index) === "return" &&
      isName(syntax, index) &&
      !/^[;}]?$/.test(textAt(syntax, index + 1)) &&
      isOnLineBefore(syntax, index + 1) &&
      isDirectlyIn(syntax, index, body[0] - 1),
  );
  return returns.map((index) => index + 1);
}

/** Whether no other function is between the token and the brace of a function. */
function isDirectlyIn(syntax: Syntax, index: number, brace: number): boolean {
  for (let open = syntax.outer[index] ?? -1; open > brace; open = syntax.outer[open] ?? -1)
    if (textAt(syntax, open) === "{" && startsFunction(syntax, open)) return false;
  return true;
}

/** Whether a brace starts the body of a function, and not that of an `if` or a loop. */
function startsFunction(syntax: Syntax, brace: number): boolean {
  const before = textAt(syntax, brace - 1);
  if (before === "=>") return true;
  if (before !== ")") return !/^(?:;|\{|\}|else|do|try|finally|:|catch)$/.test(before);
  const word = textAt(syntax, (syntax.tokens[brace - 1]?.partner ?? 0) - 1);
  return !/^(?:if|for|while|switch|catch|with|await)$/.test(word);
}
