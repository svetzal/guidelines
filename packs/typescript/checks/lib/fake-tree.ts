import { inOrder, type Tree } from "./tree.ts";

/** A project for the specs, held in memory: the text of each file by its path. */
export function fakeTree(files: Readonly<Record<string, string>>): Tree {
  return {
    files: Object.keys(files).sort(inOrder),
    read: (path) => {
      const text = files[path];
      if (text === undefined) throw new Error(`the project has no ${path}`);
      return text;
    },
  };
}
