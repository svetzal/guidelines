import type { Pattern } from "./patterns.ts";
import { importsOf, pieces } from "./source-text.ts";

/** What the settings of a test runner say about the names of tests. */

export type SettingsRunner = "jest" | "vitest" | "playwright";

export type Settings = {
  readonly patterns: readonly Pattern[];
  /** False when a pattern comes from code or a package that a check does not run. */
  readonly complete: boolean;
  /** Files with more settings, as this one names them. */
  readonly more: readonly string[];
};

type Token = { readonly kind: string; readonly text: string; readonly flags?: string };

const glob = (text: string): Pattern => ({ kind: "glob", text });

/**
 * What each runner looks for when its settings say nothing, from its documentation:
 * https://jestjs.io/docs/configuration#testmatch-arraystring
 * https://vitest.dev/config/include
 * https://playwright.dev/docs/api/class-testconfig#test-config-test-match
 */
export const DEFAULTS: Readonly<Record<SettingsRunner, readonly Pattern[]>> = {
  jest: [glob("**/__tests__/**/*.?([mc])[jt]s?(x)"), glob("**/?(*.)+(spec|test).?([mc])[jt]s?(x)")],
  vitest: [glob("**/*.{test,spec}.?(c|m)[jt]s?(x)")],
  playwright: [glob("**/*.@(spec|test).?(c|m)[jt]s?(x)")],
};

const PATTERN_KEYS = new Set(["testMatch", "testRegex", "include"]);
const FILE_KEYS = new Set(["extends", "preset"]);
/** Settings with an `include` of their own, which is not about tests. */
const OTHER_KEYS = new Set(["build", "coverage", "optimizeDeps", "plugins", "ssr", "typecheck"]);
/** Words in a list of patterns that add nothing unknown to it. */
const KNOWN_WORDS = new Set(["as", "configDefaults", "const", "include"]);

const KNOWN_PACKAGES = /^(?:vitest\/config|dotenv\/config|jest-config|ts-jest(?:\/.*)?)$/;
const SHARED_PACKAGE = /(?:^|[/-])(?:config|preset)s?(?:$|[/-])/;

export function readSettings(source: string): Settings {
  const tokens = tokensOf(source);
  const patterns: Pattern[] = [];
  const named = importsOf(source).map((one) => one.specifier);
  const shared = named.some((name) => !isPath(name) && isSharedPackage(name));
  const more = named.filter(isPath);
  let complete = !shared;
  for (let at = 0; at < tokens.length; at += 1) {
    const key = tokens[at]?.text ?? "";
    if (isShorthand(tokens, at)) complete = false;
    if (!isKey(tokens, at)) continue;
    const value = valueFrom(tokens, at + 2);
    if (OTHER_KEYS.has(key)) at += value.length + 1;
    if (PATTERN_KEYS.has(key)) {
      patterns.push(...patternsIn(key, value));
      complete &&= value.every(isReadable);
    }
    if (FILE_KEYS.has(key)) {
      const files = value.filter((token) => token.kind === "string").map((token) => token.text);
      more.push(...files.filter(isPath).map((file) => file.replace(/^<rootDir>/, ".")));
      complete &&= files.every((file) => isPath(file) || KNOWN_PACKAGES.test(file));
    }
  }
  return { patterns, complete, more };
}

const isPath = (name: string): boolean => /^(?:\.\.?|<rootDir>)(?:\/|$)/.test(name);
const isSharedPackage = (name: string): boolean =>
  SHARED_PACKAGE.test(name) && !KNOWN_PACKAGES.test(name);

function tokensOf(source: string): Token[] {
  return pieces(source).flatMap((piece): Token[] => {
    if (piece.kind !== "code") return [piece];
    return (piece.text.match(/[\w$]+|[^\s\w$]/g) ?? []).map((text) => ({
      kind: /^[\w$]/.test(text) ? "word" : "mark",
      text,
    }));
  });
}

/** `key: value`, `"key": value` or `key = value`. */
function isKey(tokens: readonly Token[], at: number): boolean {
  const kind = tokens[at]?.kind;
  return (kind === "word" || kind === "string") && isMark(tokens[at + 1], ":=");
}

/** `{ testMatch, .. }`, where the value is somewhere else. */
function isShorthand(tokens: readonly Token[], at: number): boolean {
  const token = tokens[at];
  return (
    token?.kind === "word" &&
    PATTERN_KEYS.has(token.text) &&
    isMark(tokens[at - 1], "{,") &&
    isMark(tokens[at + 1], ",}")
  );
}

const isMark = (token: Token | undefined, marks: string): boolean =>
  token?.kind === "mark" && marks.includes(token.text);

/** The tokens of a value: up to the comma, the semicolon or the bracket that ends it. */
function valueFrom(tokens: readonly Token[], start: number): Token[] {
  let depth = 0;
  const length = tokens.slice(start).findIndex((token) => {
    if (depth === 0 && isMark(token, ",;)]}")) return true;
    if (isMark(token, "([{")) depth += 1;
    if (isMark(token, ")]}")) depth -= 1;
    return false;
  });
  return tokens.slice(start, length < 0 ? undefined : start + length);
}

function patternsIn(key: string, value: readonly Token[]): Pattern[] {
  return value.flatMap((token): readonly Pattern[] => {
    if (token.text === "configDefaults") return DEFAULTS.vitest;
    if (token.kind === "regex" || (token.kind === "string" && key === "testRegex"))
      return [{ kind: "regex", text: token.text, flags: token.flags ?? "" }];
    return token.kind === "string" ? [glob(token.text)] : [];
  });
}

const isReadable = (token: Token): boolean =>
  token.kind !== "template" && (token.kind !== "word" || KNOWN_WORDS.has(token.text));
