import { posix } from "node:path";
import { fakeTree } from "./fake-tree.ts";
import type { Project } from "./gate-verdict.ts";
import { gatesOf } from "./gates.ts";
import { type Disk, findRepository, type Repository } from "./repository.ts";
import { inOrder, type Tree } from "./tree.ts";

/** A repository for the specs, held in memory: the text of each file by its path. */
export function fakeRepository(files: Readonly<Record<string, string>>, project = ""): Repository {
  const all = new Map(Object.entries(files).map(([path, text]) => [`/repository/${path}`, text]));
  const namesIn = (folder: string): string[] =>
    [...all.keys(), "/repository/.git/HEAD"]
      .filter((path) => path.startsWith(`${folder}/`))
      .map((path) => path.slice(folder.length + 1).split("/")[0] ?? "");
  const disk: Disk = {
    exists: (path) => all.has(path) || namesIn(path).length > 0,
    names: (folder) => [...new Set(namesIn(folder))].sort(inOrder),
    read: (path) => all.get(path),
  };
  return findRepository(disk, posix.join("/repository", project));
}

/** A project for the specs, with the repository around it and what its gates run. */
export function fakeProject(files: Readonly<Record<string, string>>): {
  tree: Tree;
  project: Project;
} {
  const repository = fakeRepository(files);
  const own = Object.entries(files).filter(([path]) => !path.startsWith("."));
  return {
    tree: fakeTree(Object.fromEntries(own)),
    project: { repository, gates: gatesOf(repository) },
  };
}
