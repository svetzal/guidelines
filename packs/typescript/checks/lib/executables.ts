import { posix } from "node:path";
import { optionOf } from "./programs.ts";

/** What `bun build --compile` makes, and whether a command starts it. */

export const compiles = (words: readonly string[]): boolean =>
  words[0] === "bun" && words[1] === "build" && words.includes("--compile");

/** The file that `bun build --compile` writes, without `.exe`. */
export function outputOf(words: readonly string[]): string {
  const named = optionOf(words, "--outfile");
  const entry = words.slice(2).find((word) => /\.[cm]?[jt]sx?$/.test(word)) ?? "";
  return withoutExe(named ?? posix.basename(entry).replace(/\.[^.]+$/, ""));
}

const withoutExe = (path: string): string => path.replace(/\.exe$/, "");

/** Whether a program is one of these files, from whatever folder it is started. */
export const isOneOf = (program: string, outputs: readonly string[]): boolean =>
  program.includes("/") &&
  outputs.some((output) => nameIn(withoutExe(program)) === nameIn(output) && output !== "");

/** The last part of a path, in which `${{ matrix.name }}` is one piece. */
const nameIn = (path: string): string => path.replace(/^.*\/(?![^{]*\}\})/, "");
