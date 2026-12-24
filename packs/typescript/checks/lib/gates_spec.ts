import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { fakeRepository } from "./fake-repository.ts";
import { gatesOf } from "./gates.ts";

const hone = (...commands: string[]): string =>
  JSON.stringify({ gates: commands.map((command) => ({ name: "x", command, required: true })) });
const scripts = (all: Record<string, string>): string => JSON.stringify({ scripts: all });

const runs = (files: Record<string, string>, project = ""): string[] =>
  gatesOf(fakeRepository(files, project)).runs.map(
    ({ words, folder, effect }) => `${words.join(" ")} in ${folder}: ${effect.kind}`,
  );
const obstacles = (files: Record<string, string>, project = ""): string[] =>
  gatesOf(fakeRepository(files, project)).obstacles.map(({ what }) => what);

describe("gatesOf", () => {
  it("follows the scripts of package.json, with their arguments", () =>
    assert.deepEqual(
      runs({
        ".hone-gates.json": hone("npm run check -- --x"),
        "package.json": scripts({ check: "npm run a && bunx biome check", a: "tsc", b: "vitest" }),
      }),
      ["tsc in : stops", "biome check --x in : stops"],
    ));

  it("follows the scripts before and after a script", () =>
    assert.deepEqual(
      runs({
        ".hone-gates.json": hone("npm test"),
        "package.json": scripts({ pretest: "tsc", test: "vitest", posttest: "biome ci" }),
      }),
      ["tsc in : stops", "vitest in : stops", "biome ci in : stops"],
    ));

  it("takes the package.json of the folder that a gate goes to, or the one above it", () => {
    const files = {
      ".hone-gates.json": hone("cd apps/shop && bun run lint", "npm --prefix apps/shop run lint"),
      "package.json": scripts({ lint: "wrong" }),
      "apps/shop/package.json": scripts({ lint: "biome check" }),
    };
    const run = "biome check in apps/shop: stops";
    assert.deepEqual(runs(files, "apps/shop"), ["cd apps/shop in : stops", run, run]);
    const below = { ...files, ".hone-gates.json": hone("cd apps/shop/src && bun run lint") };
    assert.equal(runs(below, "apps/shop").at(-1), run);
  });

  it("goes to a workspace by its folder or its name, and cannot follow a pattern", () => {
    const files = (command: string) => ({
      ".hone-gates.json": hone(command),
      "package.json": JSON.stringify({ workspaces: ["apps/*"] }),
      "apps/shop/package.json": JSON.stringify({
        name: "@x/shop",
        scripts: { lint: "biome check" },
      }),
    });
    const run = ["biome check in apps/shop: stops"];
    assert.deepEqual(runs(files("npm -w apps/shop run lint"), "apps/shop"), run);
    assert.deepEqual(runs(files("npm run lint -w @x/shop"), "apps/shop"), run);
    assert.deepEqual(obstacles(files("pnpm -r run lint"), "apps/shop"), ["`pnpm -r run lint`"]);
  });

  it("leaves out a script that no gate starts, and one that starts itself", () => {
    assert.deepEqual(runs({ "package.json": scripts({ lint: "biome check" }) }), []);
    const loop = {
      ".hone-gates.json": hone("npm run a"),
      "package.json": scripts({ a: "npm run a" }),
    };
    assert.deepEqual(runs(loop), []);
  });

  it("starts a tool when no script has the name", () =>
    assert.deepEqual(
      runs({ ".hone-gates.json": hone("bun run biome check"), "package.json": "{}" }),
      ["biome check in : stops"],
    ));

  it("knows that a gate that is not required stops nothing", () => {
    const gate = { gates: [{ command: "biome check", required: false, fix_command: "no" }] };
    assert.deepEqual(runs({ ".hone-gates.json": JSON.stringify(gate) }), [
      "biome check in : ignored",
    ]);
  });

  it("does not stop at a failure inside a script, as npm does not", () =>
    assert.deepEqual(
      runs({
        ".github/workflows/ci.yml": "on: push\njobs: { a: { steps: [{ run: npm run x }] } }",
        "package.json": scripts({ x: "a; b" }),
      }),
      ["a in : ignored", "b in : stops"],
    ));

  it("runs a workflow in the folder with .github, also when no repository is around it", () => {
    const text = "on: push\njobs: { a: { steps: [{ run: b, working-directory: src }] } }";
    const files = { "x/fixtures/set/one/.github/workflows/ci.yml": text };
    assert.deepEqual(runs(files, "x/fixtures/set/one"), ["b in one/src: stops"]);
  });

  it("names what it cannot follow, unless that is about another folder", () => {
    const files = {
      ".hone-gates.json": hone("./check.sh", "cd apps/api && ./check.sh", "cd apps/shop && make x"),
      ".husky/pre-commit": "",
    };
    assert.deepEqual(obstacles(files, "apps/shop"), [
      ".husky/pre-commit",
      "`./check.sh`",
      "`make x`",
    ]);
  });

  it("does not take a program that a gate built for a script", () =>
    assert.deepEqual(
      obstacles({
        ".hone-gates.json": hone("bun build a.ts --compile --outfile bin/shop", "./bin/shop -h"),
      }),
      [],
    ));

  it("names a gate file that it cannot read, and a script that it cannot take apart", () => {
    assert.deepEqual(obstacles({ ".hone-gates.json": "{" }), [".hone-gates.json"]);
    assert.deepEqual(obstacles({ ".github/workflows/ci.yml": "a: &b c" }), [
      ".github/workflows/ci.yml",
    ]);
    assert.deepEqual(obstacles({ ".hone-gates.json": hone('a "b') }), ['`a "b`']);
  });

  it("says where a run starts, with the line, and what is between", () => {
    const [run] = gatesOf(
      fakeRepository({
        ".github/workflows/ci.yml":
          "on: push\njobs:\n  a:\n    steps:\n      - run: |\n          x\n          npm test\n",
        "package.json": scripts({ test: "bun test" }),
      }),
    ).runs.slice(-1);
    assert.deepEqual(run?.source, { path: ".github/workflows/ci.yml", line: 7 });
    assert.equal(run?.shown, "`npm test`, which runs `bun test`");
    const [other] = gatesOf(
      fakeRepository({
        ".hone-gates.json": '{ "gates": [\n{ "command": "a" },\n{ "command": "tsc" }\n]}',
      }),
    ).runs.slice(-1);
    assert.deepEqual(other?.source, { path: ".hone-gates.json", line: 3 });
  });
});
