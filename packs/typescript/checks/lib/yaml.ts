/**
 * Reads the part of YAML that workflows are written in. What it does not know, such as an
 * anchor or a tag, is an error and never a guess, so that a check can say it cannot tell.
 */

export type Yaml =
  | { readonly kind: "map"; readonly line: number; readonly entries: ReadonlyMap<string, Yaml> }
  | { readonly kind: "list"; readonly line: number; readonly items: readonly Yaml[] }
  /** Any other value. A block of text has the line where its text starts. */
  | { readonly kind: "text"; readonly line: number; readonly text: string };

type Line = { readonly indent: number; readonly text: string; readonly number: number };
/** The lines that are left. An item of a list puts back what follows its dash. */
type Rest = Line[];

const KEY = /^(?:"([^"\\]*)"|'([^']*)'|([\w$./][^\s:#'"]*(?: [^\s:#'"]+)*))\s*:(?:\s+(.*))?$/;
const ITEM = /^-(?:(\s+)(.*))?$/;

export function parseYaml(source: string): Yaml {
  const lines = source
    .replace(/^\uFEFF/, "")
    .split(/\r?\n/)
    .map(lineOf);
  const start = lines.findIndex((line) => !isBlank(line));
  if (lines[start]?.text === "---") lines.splice(0, start + 1);
  const value = blockAt(lines, 0, 1);
  const left = next(lines);
  if (left !== undefined) throw fault(left);
  return value;
}

const lineOf = (text: string, index: number): Line => {
  const indent = /^ */.exec(text)?.[0].length ?? 0;
  return { indent, text: text.slice(indent).trimEnd(), number: index + 1 };
};

const isBlank = (line: Line): boolean => line.text === "" || line.text.startsWith("#");
const fault = (line: Line): Error =>
  new Error(`line ${line.number} has YAML that this check cannot read`);

/** The next line that says something, after those before it are taken away. */
function next(rest: Rest): Line | undefined {
  while (rest[0] !== undefined && isBlank(rest[0])) rest.shift();
  return rest[0];
}

/** The list or map that is indented this much or more, or an empty text. */
function blockAt(rest: Rest, least: number, line: number): Yaml {
  const first = next(rest);
  if (first === undefined || first.indent < least) return { kind: "text", line, text: "" };
  return ITEM.test(first.text) ? listAt(rest, first) : mapAt(rest, first);
}

function listAt(rest: Rest, first: Line): Yaml {
  const items: Yaml[] = [];
  for (let line = next(rest); line !== undefined; line = next(rest)) {
    const item = ITEM.exec(line.text);
    if (line.indent < first.indent || (line.indent === first.indent && item === null)) break;
    if (line.indent > first.indent) throw fault(line);
    rest.shift();
    items.push(itemOf(rest, line, item?.[1] ?? "", item?.[2] ?? ""));
  }
  return { kind: "list", line: first.number, items };
}

function itemOf(rest: Rest, line: Line, space: string, text: string): Yaml {
  if (text === "" || text.startsWith("#")) return blockAt(rest, line.indent + 1, line.number);
  const inside = { indent: line.indent + 1 + space.length, text, number: line.number };
  if (!ITEM.test(text) && !KEY.test(text)) return valueAfter(rest, line, text);
  rest.unshift(inside);
  return blockAt(rest, inside.indent, line.number);
}

function mapAt(rest: Rest, first: Line): Yaml {
  const entries = new Map<string, Yaml>();
  for (let line = next(rest); line !== undefined; line = next(rest)) {
    if (line.indent < first.indent) break;
    const match = KEY.exec(line.text);
    const key = match?.[1] ?? match?.[2] ?? match?.[3];
    if (line.indent > first.indent || key === undefined || entries.has(key)) throw fault(line);
    rest.shift();
    entries.set(key, valueAfter(rest, line, match?.[4] ?? ""));
  }
  return { kind: "map", line: first.number, entries };
}

/** What follows `key:` or a dash. */
function valueAfter(rest: Rest, line: Line, text: string): Yaml {
  if (text === "" || text.startsWith("#")) return below(rest, line);
  if (/^[|>][-+\d]*(?:\s+#.*)?$/.test(text)) return textBlock(rest, line);
  if (/^[[{]/.test(text)) return flowOf(rest, line, text);
  if (/^["']/.test(text)) return { kind: "text", line: line.number, text: quoted(line, text) };
  if (/^[&*!|>%@`]/.test(text)) throw fault(line);
  const parts = [withoutComment(text)];
  for (let more = next(rest); more !== undefined && more.indent > line.indent; more = next(rest)) {
    parts.push(withoutComment(more.text));
    rest.shift();
  }
  if (parts.some((part) => /:(?:\s|$)/.test(part))) throw fault(line);
  return { kind: "text", line: line.number, text: parts.join(" ") };
}

/** A list can have the indentation of the key that it belongs to. */
function below(rest: Rest, line: Line): Yaml {
  const first = next(rest);
  const isLevelList = first?.indent === line.indent && ITEM.test(first.text);
  return blockAt(rest, isLevelList ? line.indent : line.indent + 1, line.number);
}

const withoutComment = (text: string): string => text.replace(/(?:^|\s+)#.*$/, "");

/** The lines of `|` and of `>`, which are kept apart, so that each keeps its number. */
function textBlock(rest: Rest, line: Line): Yaml {
  const end = rest.findIndex(({ indent, text }) => text !== "" && indent <= line.indent);
  const lines = rest.splice(0, end < 0 ? rest.length : end);
  const indent = lines.find(({ text }) => text !== "")?.indent ?? 0;
  const text = lines
    .map((one) => (one.text === "" ? "" : " ".repeat(Math.max(0, one.indent - indent)) + one.text))
    .join("\n")
    .trimEnd();
  return { kind: "text", line: line.number + 1, text };
}

function quoted(line: Line, text: string): string {
  const match = /^(?:"((?:[^"\\]|\\.)*)"|'((?:[^']|'')*)')\s*(?:#.*)?$/.exec(text);
  if (match === null) throw fault(line);
  if (match[1] === undefined) return (match[2] ?? "").replaceAll("''", "'");
  return match[1].replace(/\\(.)/g, (_, escaped: string) => (escaped === "n" ? "\n" : escaped));
}

const FLOW =
  /\s+|\$\{\{.*?\}\}[^,[\]{}]*|"(?:[^"\\]|\\.)*"|'(?:[^']|'')*'|[[\]{},]|:(?=\s)|[^\s,[\]{}:"'](?:[^,[\]{}:]|:(?!\s))*/y;

/** `[a, b]` and `{ a: b }`, also when they go on over the next lines. */
function flowOf(rest: Rest, line: Line, text: string): Yaml {
  let all = withoutComment(text);
  while (!isClosed(all)) {
    const more = rest.shift();
    if (more === undefined) throw fault(line);
    all += ` ${withoutComment(more.text)}`;
  }
  const tokens = flowTokens(line, all);
  const value = flowValue(line, tokens);
  if (tokens.length > 0) throw fault(line);
  return value;
}

function isClosed(text: string): boolean {
  const marks = text.replace(/\$\{\{.*?\}\}|"[^"]*"|'[^']*'/g, "");
  return (marks.match(/[[{]/g) ?? []).length <= (marks.match(/[\]}]/g) ?? []).length;
}

function flowTokens(line: Line, text: string): string[] {
  const tokens: string[] = [];
  FLOW.lastIndex = 0;
  while (FLOW.lastIndex < text.length) {
    const token = FLOW.exec(text)?.[0];
    if (token === undefined) throw fault(line);
    if (token.trim() !== "") tokens.push(token.trim());
  }
  return tokens;
}

function flowValue(line: Line, tokens: string[]): Yaml {
  const token = tokens.shift();
  if (token === undefined || /^[\]},:&*!]/.test(token)) throw fault(line);
  if (token === "[") return { kind: "list", line: line.number, items: flowItems(line, tokens) };
  if (token === "{") return { kind: "map", line: line.number, entries: flowEntries(line, tokens) };
  const text = /^["']/.test(token) ? quoted(line, token) : token;
  return { kind: "text", line: line.number, text };
}

function flowItems(line: Line, tokens: string[]): Yaml[] {
  const items: Yaml[] = [];
  while (tokens[0] !== "]") {
    items.push(flowValue(line, tokens));
    if (tokens[0] === ",") tokens.shift();
    else if (tokens[0] !== "]") throw fault(line);
  }
  tokens.shift();
  return items;
}

function flowEntries(line: Line, tokens: string[]): Map<string, Yaml> {
  const entries = new Map<string, Yaml>();
  while (tokens[0] !== "}") {
    const key = flowValue(line, tokens);
    if (key.kind !== "text" || tokens.shift() !== ":") throw fault(line);
    entries.set(key.text, flowValue(line, tokens));
    if (tokens[0] === ",") tokens.shift();
    else if (tokens[0] !== "}") throw fault(line);
  }
  tokens.shift();
  return entries;
}
