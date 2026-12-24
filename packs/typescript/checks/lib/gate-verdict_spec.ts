import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { fakeRepository } from "./fake-repository.ts";
import { judge, reaches, runsThat } from "./gate-verdict.ts";
import { gatesOf } from "./gates.ts";

const hone = (command: string, required = true): string =>
  `{"gates":[{"command":"${command}","required":${required}}]}`;
const projectOf = (files: Record<string, string>, project = "") => {
  const repository = fakeRepository(files, project);
  return { repository, gates: gatesOf(repository) };
};
const NOTHING = { runs: [], lacks: [], faults: [], limit: "A limit." };
const LACK = { text: "no gate does it", runs: [] };

describe("judge", () => {
  it("refutes what the gates lack, at the package.json of the project", () => {
    const project = projectOf({ ".hone-gates.json": hone("a"), "package.json": "{}" });
    const verdict = judge(project, { ...NOTHING, lacks: [LACK] });
    assert.equal(verdict.followed, false);
    assert.deepEqual(verdict.locations, [{ path: "package.json" }]);
    assert.deepEqual(verdict.evidence, ["no gate does it"]);
  });

  it("says so when there is no gate at all", () => {
    const { evidence } = judge(projectOf({ "package.json": "{}" }), { ...NOTHING, lacks: [LACK] });
    assert.match(evidence.join(), /no \.hone-gates\.json and no workflow/);
  });

  it("points at the run that falls short, when that is in the project", () => {
    const own = projectOf({ ".hone-gates.json": `{\n"x":0,${hone("a").slice(1)}` });
    const lacks = (project: typeof own) => [{ text: "x", runs: project.gates.runs }];
    assert.deepEqual(judge(own, { ...NOTHING, lacks: lacks(own) }).locations, [
      { path: ".hone-gates.json", line: 2 },
    ]);
    const above = projectOf({ ".hone-gates.json": hone("a"), "x/package.json": "{}" }, "x");
    assert.deepEqual(judge(above, { ...NOTHING, lacks: lacks(above) }).locations, [
      { path: "package.json" },
    ]);
  });

  it("cannot tell what the gates lack when a part of them cannot be followed", () => {
    const verdict = judge(projectOf({ ".hone-gates.json": hone("make x") }), {
      ...NOTHING,
      lacks: [LACK],
    });
    assert.equal(verdict.followed, null);
    assert.match(
      verdict.evidence.join("\n"),
      /cannot follow 1 thing.*it does that: `make x` \(\.hone-gates\.json:1\)/,
    );
    assert.deepEqual(verdict.to_judge?.[0]?.locations, [{ path: ".hone-gates.json", line: 1 }]);
  });

  it("refutes a fault in the code whatever the gates do", () => {
    const fault = { text: "bad", places: [{ where: "a.ts", line: 3 }] };
    const verdict = judge(projectOf({ ".hone-gates.json": hone("make x") }), {
      ...NOTHING,
      faults: [fault],
    });
    assert.equal(verdict.followed, false);
    assert.deepEqual(verdict.locations, [{ path: "a.ts", line: 3 }]);
  });

  it("does not take a gate that it found for proof", () => {
    const project = projectOf({ ".hone-gates.json": hone("a") });
    const verdict = judge(project, { ...NOTHING, runs: project.gates.runs });
    assert.equal(verdict.followed, null);
    assert.deepEqual(verdict.evidence, [".hone-gates.json:1 runs `a`", "A limit."]);
  });
});

describe("runsThat", () => {
  it("tells runs that stop a change from those whose failure is lost", () => {
    const { gates } = projectOf({ ".hone-gates.json": hone("a || true; a") });
    const { counted, lost } = runsThat(gates, ({ words }) => words[0] === "a");
    assert.deepEqual([counted.length, lost.length], [1, 1]);
  });
});

describe("reaches", () => {
  const files = ["src/a.ts", "README.md"];
  const check = (folder: string | undefined, paths: string[], project = "p"): boolean =>
    reaches(fakeRepository({ "p/package.json": "" }, project), files, folder, paths);

  it("sees whether the paths of a command hold code of the project", () => {
    assert.ok(check("p", []) && check("", []) && check("", ["p"]) && check("p", ["src/"]));
    assert.ok(check("p", ["src/**/*.ts"]) && check("p", ["$FILES"]) && check(undefined, []));
    assert.ok(!check("other", []) && !check("", ["other"]) && !check("p", ["README.md", "docs"]));
  });
});
