import { posix } from "node:path";
import { isOwnFolder } from "./tree.ts";

/**
 * The repository around a project, because the gates of a project are often above its
 * folder. Paths are relative to the folder of the repository.
 */
export type Repository = {
  /** The folder of the project, which is "" when that is the repository. */
  readonly project: string;
  /** The files that say what gates run, and that the checks read. */
  readonly gateFiles: readonly string[];
  /** Files that can start commands too, and that no check reads. */
  readonly otherGateFiles: readonly string[];
  /** The text of a file, or undefined when there is none. */
  readonly read: (path: string) => string | undefined;
};

export const HONE = ".hone-gates.json";
export const WORKFLOWS = ".github/workflows";

const OTHER_GATE_FILES = [
  ".buildkite/pipeline.yml",
  ".circleci/config.yml",
  ".gitlab-ci.yml",
  ".lefthook.yml",
  ".pre-commit-config.yaml",
  ".travis.yml",
  ".woodpecker.yml",
  "Jenkinsfile",
  "amplify.yml",
  "azure-pipelines.yml",
  "bitbucket-pipelines.yml",
  "buildspec.yml",
  "lefthook.yml",
  "netlify.toml",
];
const HOOK_FOLDERS = [".githooks", ".husky"];

/** What a folder is asked for, with paths that can be links. */
export type Disk = {
  readonly exists: (path: string) => boolean;
  /** The names in a folder, sorted, or none when it cannot be read. */
  readonly names: (folder: string) => readonly string[];
  readonly read: (path: string) => string | undefined;
};

/**
 * Finds the repository that the folder of a project is in. Without one, the folder of the
 * project is all there is.
 */
export function findRepository(disk: Disk, workspace: string): Repository {
  const { root, isGit } = rootOf(disk, workspace);
  const folders = foldersDown(root, workspace);
  const inFolder = (folder: string, name: string): string => posix.join(folder, name);
  const has = (path: string): boolean => disk.exists(posix.join(root, path));
  const hooks = (folder: string): string[] =>
    HOOK_FOLDERS.flatMap((name) =>
      disk
        .names(posix.join(root, folder, name))
        .filter((hook) => /^[a-z-]+$/.test(hook))
        .map((hook) => posix.join(folder, name, hook)),
    );
  return {
    project: posix.relative(root, workspace),
    gateFiles: [
      ...folders.map((folder) => inFolder(folder, HONE)).filter(has),
      ...workflowsOf(disk, root, isGit ? folders.slice(0, 1) : folders),
    ],
    otherGateFiles: folders.flatMap((folder) => [
      ...OTHER_GATE_FILES.map((name) => inFolder(folder, name)).filter(has),
      ...hooks(folder),
    ]),
    read: (path) => disk.read(posix.join(root, path)),
  };
}

/**
 * The nearest folder with `.git`. A project in a folder such as `fixtures` is not a part of
 * the code around it, so the gates of that code are not its own.
 */
function rootOf(disk: Disk, workspace: string): { root: string; isGit: boolean } {
  for (let folder = workspace; ; folder = posix.dirname(folder)) {
    if (disk.exists(posix.join(folder, ".git"))) return { root: folder, isGit: true };
    const parent = posix.dirname(folder);
    if (parent === folder) return { root: workspace, isGit: false };
    if (parent !== "/" && !isOwnFolder(posix.basename(parent).replace(/^\.+/, "")))
      return { root: folder, isGit: false };
  }
}

/** The folders from the root down to the project, both included, relative to the root. */
function foldersDown(root: string, workspace: string): string[] {
  const parts = posix
    .relative(root, workspace)
    .split("/")
    .filter((part) => part !== "");
  return ["", ...parts.map((_, index) => parts.slice(0, index + 1).join("/"))];
}

/** GitHub reads only the workflows at the root of a repository. */
function workflowsOf(disk: Disk, root: string, folders: readonly string[]): string[] {
  const all = folders.map((folder) =>
    disk
      .names(posix.join(root, folder, WORKFLOWS))
      .filter((name) => /\.ya?ml$/.test(name))
      .map((name) => posix.join(folder, WORKFLOWS, name)),
  );
  return all.find((names) => names.length > 0) ?? [];
}
