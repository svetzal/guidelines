import assert from "node:assert/strict";
import { posix } from "node:path";
import { describe, it } from "node:test";
import { type Disk, findRepository } from "./repository.ts";

function fakeDisk(...paths: string[]): Disk {
  const inside = (folder: string): string[] =>
    paths
      .filter((path) => path.startsWith(`${folder}/`))
      .map((path) => path.slice(folder.length + 1));
  return {
    exists: (path) => paths.includes(path) || inside(path).length > 0,
    names: (folder) => [...new Set(inside(folder).map((path) => path.split("/")[0] ?? ""))].sort(),
    read: (path) => (paths.includes(path) ? posix.basename(path) : undefined),
  };
}

describe("findRepository", () => {
  it("finds the gates above a project, up to the folder with .git", () => {
    const disk = fakeDisk(
      "/w/.hone-gates.json",
      "/w/r/.git/HEAD",
      "/w/r/.hone-gates.json",
      "/w/r/.github/workflows/ci.yml",
      "/w/r/.github/workflows/notes.md",
      "/w/r/apps/shop/.hone-gates.json",
      "/w/r/apps/shop/.github/workflows/copied.yml",
      "/w/r/apps/shop/package.json",
    );
    const { project, gateFiles, read } = findRepository(disk, "/w/r/apps/shop");
    assert.equal(project, "apps/shop");
    assert.deepEqual(gateFiles, [
      ".hone-gates.json",
      "apps/shop/.hone-gates.json",
      ".github/workflows/ci.yml",
    ]);
    assert.equal(read("apps/shop/package.json"), "package.json");
    assert.equal(read("none"), undefined);
  });

  it("looks only at the project when it is in no repository", () => {
    const disk = fakeDisk("/w/.hone-gates.json", "/w/shop/.github/workflows/ci.yml");
    const { project, gateFiles } = findRepository(disk, "/w/shop");
    assert.equal(project, "");
    assert.deepEqual(gateFiles, [".github/workflows/ci.yml"]);
  });

  it("does not take the gates of a repository for those of a fixture in it", () => {
    const disk = fakeDisk("/r/.git/HEAD", "/r/.hone-gates.json", "/r/fixtures/one/pass/a.ts");
    const { project, gateFiles } = findRepository(disk, "/r/fixtures/one/pass");
    assert.equal(project, "pass");
    assert.deepEqual(gateFiles, []);
  });

  it("names the files that start commands in another way", () => {
    const disk = fakeDisk(
      "/r/.git/HEAD",
      "/r/.gitlab-ci.yml",
      "/r/.husky/_/husky.sh",
      "/r/.husky/pre-commit",
    );
    assert.deepEqual(findRepository(disk, "/r").otherGateFiles, [
      ".gitlab-ci.yml",
      ".husky/pre-commit",
    ]);
  });
});
