import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { fakeTree } from "./fake-tree.ts";
import { packagesOf, type Runner, readPackage, runnersOf, runs } from "./packages.ts";

const runners = (content: object, isBrowserTest = false): Runner[] =>
  runnersOf(readPackage("package.json", JSON.stringify(content)), isBrowserTest);

describe("packagesOf", () => {
  const packages = packagesOf(
    fakeTree({ "package.json": '{"name":"shop"}', "apps/web/package.json": '{"name":"web"}' }),
  );

  it("gives a file to the nearest package above it", () => {
    assert.equal(packages.of("apps/web/src/a.ts")?.name, "web");
    assert.equal(packages.of("apps/api/src/a.ts")?.name, "shop");
  });

  it("lists the packages above, the nearest first", () =>
    assert.deepEqual(
      packages.above("apps/web/a.ts").map((one) => one.name),
      ["web", "shop"],
    ));
});

describe("readPackage", () => {
  for (const text of ["{ not JSON", "[]", "null", ""])
    it(`says that ${JSON.stringify(text)} cannot be read`, () =>
      assert.equal(readPackage("package.json", text).readable, false));

  it("takes a file that starts with a byte order mark", () =>
    assert.equal(readPackage("package.json", '\uFEFF{"name":"a"}').name, "a"));

  it("leaves out scripts that are no text", () =>
    assert.deepEqual(readPackage("package.json", '{"scripts":{"a":1,"b":"c"}}').scripts, ["c"]));
});

describe("runnersOf", () => {
  const devDependencies = { "@playwright/test": "1", jest: "30", vitest: "4" };

  it("believes the scripts before the dependencies", () =>
    assert.deepEqual(runners({ scripts: { test: "vitest run" }, devDependencies }), ["vitest"]));
  it("reads the dependencies when no script starts a runner", () =>
    assert.deepEqual(runners({ scripts: { test: "turbo test" }, devDependencies }), [
      "jest",
      "vitest",
    ]));
  it("takes the settings of Jest for its use", () =>
    assert.deepEqual(runners({ jest: {} }), ["jest"]));
  it("gives a browser test to Playwright", () =>
    assert.deepEqual(runners({ scripts: { test: "vitest" }, devDependencies }, true), [
      "playwright",
    ]));
  it("gives the rest to Playwright only when there is no other", () =>
    assert.deepEqual(runners({ scripts: { test: "playwright test" } }), ["playwright"]));
  it("knows bun test", () =>
    assert.deepEqual(runners({ scripts: { test: "bun test" }, devDependencies }), ["other"]));
  it("knows none when nothing shows it", () => assert.deepEqual(runners({}), []));
});

describe("runs", () => {
  const started: [string, Runner][] = [
    ["tsc && jest --ci", "jest"],
    ["npx vitest@latest run", "vitest"],
    ["node --import x node_modules/jest/bin/jest.js", "jest"],
    ["node_modules/.bin/playwright test", "playwright"],
    ["bun --bail test src", "other"],
    ["node --test src/*_spec.ts", "other"],
  ];
  for (const [script, runner] of started)
    it(`sees ${runner} in ${script}`, () => assert.equal(runs(script, runner), true));

  const absent: [string, Runner][] = [
    ["rm -rf .cache/jest", "jest"],
    ["eslint-plugin-vitest", "vitest"],
    ["bun run test", "other"],
  ];
  for (const [script, runner] of absent)
    it(`sees no ${runner} in ${script}`, () => assert.equal(runs(script, runner), false));
});
