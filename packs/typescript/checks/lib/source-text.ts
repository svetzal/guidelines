/**
 * Splits TypeScript or JavaScript into code, strings and regular expressions, and drops
 * the comments. It is no parser: it knows only enough to tell a comment from the `/*` in
 * the string "src/*.ts".
 */

export type Piece =
  | { readonly kind: "code"; readonly text: string }
  /** A string, without its quotes and escapes. */
  | { readonly kind: "string"; readonly text: string }
  /** A template that holds `${..}`, so its value cannot be read. */
  | { readonly kind: "template"; readonly text: string }
  | { readonly kind: "regex"; readonly text: string; readonly flags: string };

export type Import = {
  /** What is imported, such as `import { test }`. Empty for `import("..")`. */
  readonly clause: string;
  readonly specifier: string;
};

const TOKEN = new RegExp(
  [
    String.raw`\/\/[^\n]*`,
    String.raw`\/\*[\s\S]*?(?:\*\/|$)`,
    String.raw`"(?:[^"\\\n]+|\\[\s\S])*"?`,
    String.raw`'(?:[^'\\\n]+|\\[\s\S])*'?`,
    "`(?:[^`\\\\]+|\\\\[\\s\\S])*`?",
    "[^\"'`/]+",
    String.raw`\/`,
  ].join("|"),
  "y",
);
const REGEX = /\/((?:\\.|\[(?:\\.|[^\]\\\n])*\]|[^/\\\n[])+)\/([a-z]*)/y;

/** A `/` after one of these starts a regular expression, and after anything else divides. */
const BEFORE_REGEX = /(?:^|[(,=:[!&|?{;]|=>|\breturn)\s*$/;

export function pieces(source: string, onComment?: (text: string, at: number) => void): Piece[] {
  const found: Piece[] = [];
  let at = 0;
  let code = "";
  const add = (piece: Piece): void => {
    if (code !== "") found.push({ kind: "code", text: code });
    code = "";
    found.push(piece);
  };
  while (at < source.length) {
    const token = matchAt(TOKEN, source, at)?.[0] ?? source.charAt(at);
    const regex = token === "/" && BEFORE_REGEX.test(code) ? matchAt(REGEX, source, at) : null;
    at += regex?.[0].length ?? token.length;
    if (regex) add({ kind: "regex", text: regex[1] ?? "", flags: regex[2] ?? "" });
    else if (/^["'`]/.test(token)) add(stringPiece(token));
    else if (/^\/[/*]/.test(token)) onComment?.(token, at - token.length);
    if (!regex && !/^["'`]/.test(token)) code += /^\/[/*]/.test(token) ? " " : token;
  }
  return code === "" ? found : [...found, { kind: "code", text: code }];
}

/** A comment, with its marks, and the line where it starts. */
export type Comment = { readonly text: string; readonly line: number };

export function commentsOf(source: string): Comment[] {
  const found: Comment[] = [];
  pieces(source, (text, at) => {
    found.push({ text, line: source.slice(0, at).split("\n").length });
  });
  return found;
}

/** The imports of a file: `import`, `export .. from`, `import()`, `require()` and mocks. */
export function importsOf(source: string): Import[] {
  let before = "";
  return pieces(source).flatMap((piece) => {
    const opening = /\b(?:from|import|(?:import|require|mock)\s*\()\s*$/.test(before);
    const clause = /\b(?:import|export)\b(?!.*\b(?:import|export)\b).*\bfrom\s*$/s.exec(before);
    before = piece.kind === "code" ? piece.text : "";
    return piece.kind === "string" && opening
      ? [{ clause: clause?.[0] ?? "", specifier: piece.text }]
      : [];
  });
}

/** The code with every string and regular expression made empty. */
export function codeOnly(source: string): string {
  return pieces(source)
    .map((piece) => (piece.kind === "code" ? piece.text : '""'))
    .join("");
}

function matchAt(pattern: RegExp, source: string, at: number): RegExpExecArray | null {
  pattern.lastIndex = at;
  return pattern.exec(source);
}

function stringPiece(token: string): Piece {
  const quote = token.charAt(0);
  const end = token.length > 1 && token.endsWith(quote) ? -1 : undefined;
  const text = token.slice(1, end);
  if (quote === "`" && text.includes("${")) return { kind: "template", text };
  return { kind: "string", text: text.replace(/\\([\s\S])/g, "$1") };
}
