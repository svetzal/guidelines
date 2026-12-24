import { type Dirent, existsSync, readdirSync, readFileSync, statSync, writeSync } from "node:fs";
import { join, resolve } from "node:path";
import { findRepository, type Repository } from "./repository.ts";
import { inOrder, isHidden, isOwnFolder, type Tree } from "./tree.ts";

/** The only code of the checks that touches the disk. It writes to stdout and nothing else. */

export const readText = (path: string): string => readFileSync(path, "utf8");

/** Lists the project in a folder. It throws when the folder cannot be read. */
export function readTree(root: string): Tree {
  const files = filesIn(root, "", readdirSync(root, { withFileTypes: true }));
  return { files: files.sort(inOrder), read: (path) => readText(join(root, path)) };
}

/** Finds the repository around a project, and the files that say what its gates run. */
export function readRepository(workspace: string): Repository {
  const names = (folder: string): string[] =>
    entriesOf(folder)
      .map((entry) => entry.name)
      .sort(inOrder);
  return findRepository({ exists: existsSync, names, read: readIfThere }, resolve(workspace));
}

function readIfThere(path: string): string | undefined {
  try {
    return readText(path);
  } catch {
    return undefined;
  }
}

/** Writes all of the text, also to a pipe that takes only a part of it at a time. */
export function writeOut(text: string): void {
  let rest = Buffer.from(text, "utf8");
  while (rest.length > 0) rest = rest.subarray(writeSome(rest));
}

function writeSome(bytes: Buffer): number {
  try {
    return writeSync(1, bytes);
  } catch (error) {
    if (error instanceof Error && "code" in error && error.code === "EAGAIN") return 0;
    throw error;
  }
}

function filesIn(root: string, folder: string, entries: readonly Dirent[]): string[] {
  return entries.flatMap((entry) => {
    const path = folder === "" ? entry.name : `${folder}/${entry.name}`;
    if (entry.isDirectory()) return isOwnFolder(entry.name) ? filesBelow(root, path) : [];
    return !isHidden(entry.name) && isFile(root, path, entry) ? [path] : [];
  });
}

/** A folder that cannot be read counts as empty, and so does another git repository. */
function filesBelow(root: string, folder: string): string[] {
  const entries = entriesOf(join(root, folder));
  return entries.some((entry) => entry.name === ".git") ? [] : filesIn(root, folder, entries);
}

function entriesOf(folder: string): Dirent[] {
  try {
    return readdirSync(folder, { withFileTypes: true });
  } catch {
    return [];
  }
}

/** A link to a file is a file. A link to a folder is not followed. */
function isFile(root: string, path: string, entry: Dirent): boolean {
  if (!entry.isSymbolicLink()) return entry.isFile();
  return statSync(join(root, path), { throwIfNoEntry: false })?.isFile() ?? false;
}
