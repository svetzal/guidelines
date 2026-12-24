import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { optionOf, readProgram } from "./programs.ts";

const read = (line: string) => readProgram(line.split(" "));
const tool = (line: string): string => {
  const program = read(line);
  return program.kind === "tool" ? program.words.join(" ") : program.kind;
};

describe("readProgram", () => {
  it("finds a tool behind what starts it, wherever it is installed", () => {
    for (const start of [
      "biome",
      "bunx biome",
      "$HOME/.bun/bin/bunx biome",
      "bunx --bun @biomejs/biome@2.6.0",
      "npx --yes @biomejs/biome",
      "npx -p @biomejs/biome biome",
      "npm exec -- biome",
      "pnpm exec biome",
      "yarn dlx biome",
      "./node_modules/.bin/biome",
      "CI=1 FORCE=0 biome",
      "env CI=1 biome",
      "timeout 60 biome",
      "time biome",
    ])
      assert.equal(tool(`${start} check .`), "biome check .", start);
    assert.equal(tool("node node_modules/@typescript/native/bin/tsc -p x"), "tsc -p x");
  });

  it("keeps the commands that a package manager has itself", () => {
    for (const line of [
      "bun test --coverage",
      "bun build a.ts --compile",
      "npm audit",
      "yarn audit",
    ])
      assert.equal(tool(line), line);
    assert.equal(tool("npm --loglevel=error audit"), "npm audit");
  });

  it("sees a script of package.json, its arguments and its folder", () => {
    const script = { kind: "script", args: [], folder: "", elsewhere: undefined };
    for (const line of ["npm run lint", "yarn lint", "pnpm lint", "bun run lint", "bun lint"])
      assert.deepEqual(
        { ...read(line), otherwise: undefined },
        { ...script, name: "lint", otherwise: undefined },
        line,
      );
    assert.deepEqual(read("npm test -- --coverage"), {
      ...script,
      name: "test",
      args: ["--coverage"],
      otherwise: undefined,
    });
    assert.deepEqual(read("npm t"), { ...script, name: "test", otherwise: undefined });
    for (const line of [
      "npm --prefix apps/a run x",
      "pnpm -C apps/a run x",
      "bun run --cwd=apps/a x",
    ])
      assert.equal((read(line) as { folder?: string }).folder, "apps/a", line);
    assert.equal((read("npm run x -w apps/a") as { elsewhere?: string }).elsewhere, "apps/a");
    assert.equal((read("pnpm -r run x") as { elsewhere?: string }).elsewhere, "*");
  });

  it("takes a name that is no script as a program", () =>
    assert.deepEqual((read("bun run biome check") as { otherwise?: string[] }).otherwise, [
      "biome",
      "check",
    ]));

  it("knows the scripts that installing and publishing start", () => {
    assert.equal(read("npm ci").kind, "scripts");
    assert.equal(read("npm publish").kind, "scripts");
  });

  it("cannot follow a script file, a program of the project or a task runner", () => {
    for (const line of [
      "./scripts/check.sh",
      "scripts/check",
      "bash scripts/check.sh",
      "sh -e check.sh",
      "source env.sh",
      "node scripts/check.mjs",
      "node --import tsx check.ts",
      "bun scripts/check.ts",
      "bun run scripts/check.ts",
      "python3 check.py",
      "make lint",
      "just lint",
      "npx turbo run lint",
      "run-s lint test",
      "cargo run -p xtask",
      "cargo xtask check",
      "$CHECK",
      "xargs biome",
    ])
      assert.equal(read(line).kind, "obstacle", line);
  });

  it("takes other programs as they are, and what is built as no script", () => {
    for (const line of [
      "cargo test",
      "echo biome check",
      "node -e 1",
      "./build/shop --version",
      "node --test",
    ])
      assert.equal(tool(line), line);
  });

  it("reads the script in sh -c", () =>
    assert.deepEqual(readProgram(["bash", "-c", "a && b"]), { kind: "shell", script: "a && b" }));
});

describe("optionOf", () => {
  it("reads a value after = or a space", () => {
    assert.equal(optionOf(["a", "--level=high"], "--level"), "high");
    assert.equal(optionOf(["a", "--level", "high"], "--level"), "high");
    assert.equal(optionOf(["a"], "--level"), undefined);
  });
});
