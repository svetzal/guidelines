import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { fakeProject } from "./fake-repository.ts";
import { checkPlatforms, checkSmokeTest } from "./gate-executables.ts";

const BUILD = "bun build src/cli.ts --compile --outfile=build/shop";
const hone = (...commands: string[]): string =>
  JSON.stringify({ gates: commands.map((command) => ({ command })) });
const PACKAGE = JSON.stringify({ scripts: { build: BUILD } });

type Check = typeof checkSmokeTest;
const verdictOf = (check: Check, files: Record<string, string>) => {
  const { tree, project } = fakeProject({ "package.json": PACKAGE, "src/cli.ts": "", ...files });
  return check(tree, project);
};

describe("checkSmokeTest", () => {
  const followed = (...commands: string[]) =>
    verdictOf(checkSmokeTest, { ".hone-gates.json": hone(...commands) }).followed;

  it("finds nothing wrong when a gate builds the executable and starts it", () => {
    assert.equal(followed("bun run build", "./build/shop --version"), null);
    assert.equal(followed(`${BUILD}.exe && build/shop.exe --help`), null);
  });

  it("refutes gates that do not build it, do not start it, or go on when it crashes", () => {
    assert.equal(followed("bun test"), false);
    assert.equal(followed("bun run build", "shop --version"), false);
    assert.equal(followed("bun run build", "test -x build/shop"), false);
    assert.equal(followed("bun run build", "./build/shop --version || true"), false);
  });

  it("asks a person about a test that names the executable", () => {
    const verdict = verdictOf(checkSmokeTest, {
      ".hone-gates.json": hone("bun run build", "bun test"),
      "src/cli_spec.ts": 'spawn("build/shop");',
    });
    assert.deepEqual(verdict.to_judge?.[0]?.locations, [{ path: "src/cli_spec.ts" }]);
  });

  it("does not apply to a program that nothing compiles", () =>
    assert.equal(verdictOf(checkSmokeTest, { "package.json": "{}" }).applicable, false));
});

describe("checkPlatforms", () => {
  const workflow = (systems: string, smoke = "./shop --version"): string =>
    [
      "on: push",
      "jobs:",
      "  build:",
      "    strategy:",
      "      matrix:",
      "        include:",
      "          - { os: macos-15, target: bun-darwin-arm64 }",
      "          - { os: windows-latest, target: bun-windows-x64 }",
      `    runs-on: ${systems}`,
      "    steps:",
      "      - run: bun build src/cli.ts --compile --target=${{ matrix.target }} --outfile=shop",
      "        shell: bash",
      `      - run: ${smoke}`,
      "        shell: bash",
    ].join("\n");
  const check = (text: string) => verdictOf(checkPlatforms, { ".github/workflows/ci.yml": text });

  it("finds nothing wrong when the executable starts on every system it is built for", () =>
    assert.equal(check(workflow("${{ matrix.os }}")).followed, null));

  it("refutes a system on which nothing starts it", () => {
    const verdict = check(workflow("macos-15"));
    assert.equal(verdict.followed, false);
    assert.match(verdict.evidence.join(), /Windows/);
    assert.doesNotMatch(verdict.evidence.join(), /never.*macOS/);
    assert.equal(check(workflow("${{ matrix.os }}", "echo built")).followed, false);
  });

  it("cannot tell on which system a runner of the project is", () =>
    assert.equal(check(workflow("[self-hosted]")).followed, null));

  it("cannot tell for one system and a gate that a person starts", () => {
    const files = (target: string) => ({
      ".hone-gates.json": hone("bun run build", "./build/shop --version"),
      "package.json": JSON.stringify({ scripts: { build: `${BUILD} ${target}` } }),
    });
    assert.equal(verdictOf(checkPlatforms, files("--target=bun-linux-x64")).followed, null);
    const two = files("--target=bun-linux-x64 && bun build a.ts --compile --target=bun-darwin-x64");
    assert.equal(verdictOf(checkPlatforms, two).followed, false);
  });

  it("does not apply when nothing says which systems it is for", () =>
    assert.equal(
      verdictOf(checkPlatforms, { ".hone-gates.json": hone("bun run build") }).applicable,
      false,
    ));
});
