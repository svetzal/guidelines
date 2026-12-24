import { commentsOf } from "./source-text.ts";
import { isSource } from "./test-files.ts";
import type { Tree } from "./tree.ts";
import type { Place } from "./verdict.ts";

/** Comments that switch off a rule of Biome or an error of TypeScript. */

const LINT = /^\/[/*]+\s*biome-ignore(?:-all|-start)?\s+lint(\/[\w/-]*)?\s*(?:[:(]|$)/;

/**
 * The `biome-ignore` comments that switch off all rules, or a whole group. Biome refuses
 * one without a reason by itself, and takes these.
 */
export const blanketLintSuppressions = (tree: Tree): Place[] =>
  inSources(tree, (text) => {
    const match = LINT.exec(text);
    return match !== null && (match[1] ?? "").split("/").filter((part) => part !== "").length < 2;
  });

const TYPES = /^\/[/*]+\s*@ts-(?:ignore|expect-error|nocheck)\b([\s\S]*)$/;

/** The comments that hide an error of the compiler, and give no reason there or just above. */
export function undocumentedTypeSuppressions(tree: Tree): Place[] {
  return inSources(tree, (text, before) => {
    const rest = TYPES.exec(text)?.[1];
    return rest !== undefined && !holdsWords(rest) && !(before !== undefined && holdsWords(before));
  });
}

/** Whether a text says something, and not only `TS2322` or marks. */
const holdsWords = (text: string): boolean => !TYPES.test(text) && /[A-Za-z]{3}/.test(text);

function inSources(
  tree: Tree,
  isFault: (text: string, before: string | undefined) => boolean,
): Place[] {
  return tree.files.filter(isSource).flatMap((path) => {
    const comments = commentsOf(tree.read(path), path);
    return comments
      .filter(({ text, line }, at) => {
        const above = comments[at - 1];
        const end = above === undefined ? 0 : above.line + above.text.split("\n").length;
        return isFault(text, end === line ? above?.text : undefined);
      })
      .map(({ line }) => ({ where: path, line }));
  });
}
