import { canHoldJsx, type Token, tokenize } from "./tokens.ts";

/**
 * What a check needs that looks at the text of a file and not at its syntax: its code, its
 * strings, its comments and its imports.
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

/** The path says whether `<` can start JSX. */
export function pieces(source: string, path = ""): Piece[] {
  const { tokens, comments } = tokenize(source, canHoldJsx(path));
  const found: Piece[] = [];
  let from = 0;
  const addCode = (to: number): void => {
    const inside = comments.filter(({ at }) => at >= from && at < to);
    let text = "";
    for (const comment of inside) {
      text += `${source.slice(from, comment.at)} `;
      from = comment.at + comment.text.length;
    }
    text += source.slice(from, to);
    if (text !== "") found.push({ kind: "code", text });
  };
  for (let index = 0; index < tokens.length; index++) {
    const token = tokens[index];
    if (token === undefined || !/^(?:string|template|regex)$/.test(token.kind)) continue;
    addCode(token.at);
    if (token.partner > index) index = token.partner;
    from = tokens[index]?.end ?? token.end;
    found.push(pieceOf(token, source.slice(token.at, from)));
  }
  addCode(source.length);
  return found;
}

/** A comment, with its marks, and the line where it starts. */
export type Comment = { readonly text: string; readonly line: number };

export const commentsOf = (source: string, path = ""): Comment[] =>
  tokenize(source, canHoldJsx(path)).comments.map(({ text, at }) => ({
    text,
    line: source.slice(0, at).split("\n").length,
  }));

/** The imports of a file: `import`, `export .. from`, `import()`, `require()` and mocks. */
export function importsOf(source: string, path = ""): Import[] {
  let before = "";
  return pieces(source, path).flatMap((piece) => {
    const opening = /\b(?:from|import|(?:import|require|mock)\s*\()\s*$/.test(before);
    const clause = /\b(?:import|export)\b(?!.*\b(?:import|export)\b).*\bfrom\s*$/s.exec(before);
    before = piece.kind === "code" ? piece.text : "";
    return piece.kind === "string" && opening
      ? [{ clause: clause?.[0] ?? "", specifier: piece.text }]
      : [];
  });
}

/** The code with every string and regular expression made empty. */
export function codeOnly(source: string, path = ""): string {
  return pieces(source, path)
    .map((piece) => (piece.kind === "code" ? piece.text : '""'))
    .join("");
}

function pieceOf({ kind }: Token, text: string): Piece {
  if (kind === "regex") {
    const end = text.lastIndexOf("/");
    return { kind, text: text.slice(1, end), flags: text.slice(end + 1) };
  }
  const isTemplate = kind === "template" && text.includes("${");
  return isTemplate
    ? { kind, text: withoutQuotes(text) }
    : { kind: "string", text: stringValue(text) };
}

/** What a string says, without its quotes and escapes. */
export const stringValue = (text: string): string =>
  withoutQuotes(text).replace(/\\([\s\S])/g, "$1");

function withoutQuotes(text: string): string {
  const isClosed = text.length > 1 && text.endsWith(text.charAt(0));
  return text.slice(1, isClosed ? -1 : undefined);
}
