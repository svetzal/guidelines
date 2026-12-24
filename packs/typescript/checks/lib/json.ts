/** Reads the JSON files of a project, which can be anything. */

export const isRecord = (value: unknown): value is Record<string, unknown> =>
  typeof value === "object" && value !== null && !Array.isArray(value);

/** The value in a JSON text, or undefined when it is not JSON. */
export function parseJson(text: string): unknown {
  try {
    return JSON.parse(text.replace(/^\uFEFF/, ""));
  } catch {
    return undefined;
  }
}

const COMMENT_OR_STRING = /"(?:[^"\\\n]|\\.)*"|\/\/[^\n]*|\/\*[\s\S]*?\*\//g;
const TRAILING_COMMA_OR_STRING = /"(?:[^"\\\n]|\\.)*"|,(?=\s*[\]}])/g;

/** The same for JSON that can have comments and trailing commas. */
export function parseJsonc(text: string): unknown {
  const strings = (match: string): string => (match.startsWith('"') ? match : "");
  return parseJson(
    text.replace(COMMENT_OR_STRING, strings).replace(TRAILING_COMMA_OR_STRING, strings),
  );
}

/** What is at the end of a path of keys, such as `linter`, `enabled`. */
export const valueAt = (value: unknown, ...keys: readonly string[]): unknown =>
  keys.reduce<unknown>((inside, key) => (isRecord(inside) ? inside[key] : undefined), value);
