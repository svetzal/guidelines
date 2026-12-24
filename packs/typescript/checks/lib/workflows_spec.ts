import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { readWorkflow } from "./workflows.ts";

const job = (steps: string, more = ""): string =>
  `on: [push]\njobs:\n  test:\n    runs-on: ubuntu-latest\n${more}    steps:\n${steps}`;
const effectOf = (text: string): string | undefined => readWorkflow(text).scripts[0]?.effect.kind;

describe("readWorkflow", () => {
  it("gives each script with its line and folder", () => {
    const { scripts } = readWorkflow(
      job(
        "      - uses: actions/checkout@v5\n      - run: a\n      - run: |\n          b\n        working-directory: ./x/\n",
        "    defaults:\n      run:\n        working-directory: apps/shop\n",
      ),
    );
    assert.deepEqual(
      scripts.map(({ text, line, folder }) => ({ text, line, folder })),
      [
        { text: "a", line: 10, folder: "apps/shop" },
        { text: "b", line: 12, folder: "x" },
      ],
    );
  });

  it("does not know a folder that is worked out, or where the code is after an odd checkout", () => {
    const step = "      - run: a\n        working-directory: ${{ matrix.dir }}\n";
    assert.equal(readWorkflow(job(step)).scripts[0]?.folder, undefined);
    const odd = "      - uses: actions/checkout@v5\n        with: { path: src }\n      - run: a\n";
    assert.equal(readWorkflow(job(odd)).scripts[0]?.folder, undefined);
    const other =
      "      - uses: actions/checkout@v5\n        with: { path: tap, repository: a/b }\n      - run: a\n";
    assert.equal(readWorkflow(job(other)).scripts[0]?.folder, "");
  });

  it("stops at a failure, and in a pipe only when the shell is named", () => {
    const [plain, named, other] = readWorkflow(
      job(
        "      - run: a\n      - run: b\n        shell: bash\n      - run: c\n        shell: sh\n",
      ),
    ).scripts.map(({ shell }) => shell);
    assert.deepEqual(plain, { stopsAtFailure: true, stopsInPipes: false });
    assert.deepEqual(named, { stopsAtFailure: true, stopsInPipes: true });
    assert.deepEqual(other, { stopsAtFailure: true, stopsInPipes: false });
  });

  it("cannot follow a script for another shell, or on Windows, where that is PowerShell", () => {
    const step = "      - run: a\n        shell: python\n";
    assert.deepEqual(readWorkflow(job(step)).scripts, []);
    assert.equal(readWorkflow(job(step)).obstacles.length, 1);
    const windows = readWorkflow(
      "on: push\njobs: { a: { runs-on: windows-latest, steps: [{ run: b }] } }",
    );
    assert.equal(windows.scripts[0]?.effect.kind, "maybe");
  });

  it("leaves out what is switched off", () => {
    for (const off of ["false", "${{ false }}"]) {
      const { scripts, obstacles } = readWorkflow(
        job(
          `      - run: a\n        if: ${off}\n      - uses: x/lint-action@v1\n        if: ${off}\n`,
        ),
      );
      assert.deepEqual([scripts, obstacles], [[], []]);
      assert.deepEqual(readWorkflow(job("      - run: a\n", `    if: ${off}\n`)).scripts, []);
    }
  });

  it("does not know whether a step with a condition runs", () => {
    assert.equal(effectOf(job("      - run: a\n        if: github.actor != 'x'\n")), "maybe");
    assert.equal(effectOf(job("      - run: a\n", "    if: github.ref == 'x'\n")), "maybe");
    for (const always of ["always()", "${{ !cancelled() }}", "success()"])
      assert.equal(effectOf(job(`      - run: a\n        if: "${always}"\n`)), "stops", always);
  });

  it("knows that a failure stops nothing with continue-on-error", () => {
    assert.equal(effectOf(job("      - run: a\n        continue-on-error: true\n")), "ignored");
    assert.equal(effectOf(job("      - run: a\n", "    continue-on-error: true\n")), "ignored");
    assert.equal(effectOf(job("      - run: a\n        continue-on-error: ${{ x }}\n")), "maybe");
  });

  it("looks at what starts the workflow", () => {
    const with_ = (on: string): string | undefined =>
      effectOf(job("      - run: a\n").replace("on: [push]", on));
    for (const on of [
      "on: push",
      '"on": pull_request',
      "on:\n  push:\n    tags: ['v*']",
      "on: [schedule, push]",
    ])
      assert.equal(with_(on), "stops", on);
    for (const on of ["on: workflow_dispatch", "on:\n  schedule:\n    - cron: '0 0 * * *'"])
      assert.equal(with_(on), "ignored", on);
    for (const on of ["on: workflow_call", "on: workflow_run"])
      assert.equal(with_(on), "maybe", on);
  });

  it("cannot follow a workflow or an action that may run the command", () => {
    const { obstacles } = readWorkflow(
      "on: push\njobs:\n  a:\n    uses: ./.github/workflows/b.yml\n  b:\n    steps:\n" +
        "      - uses: ./actions/x\n      - uses: org/biome-action@v1\n      - uses: actions/checkout@v5\n",
    );
    assert.deepEqual(
      obstacles.map(({ line, what }) => ({ line, what })),
      [
        { line: 4, what: "the workflow ./.github/workflows/b.yml" },
        { line: 7, what: "the action ./actions/x" },
        { line: 8, what: "the action org/biome-action@v1" },
      ],
    );
  });

  it("knows the systems of a job, also from its matrix", () => {
    const systems = (more: string) =>
      readWorkflow(`on: push\njobs:\n  a:\n${more}    steps:\n      - run: b\n`).scripts[0]
        ?.systems;
    assert.deepEqual(systems("    runs-on: macos-14\n"), ["macOS"]);
    assert.deepEqual(systems("    runs-on: [self-hosted, x]\n"), undefined);
    const listed = "    strategy:\n      matrix:\n        os: [ubuntu-latest, windows-latest]\n";
    assert.deepEqual(systems(`${listed}    runs-on: \${{ matrix.os }}\n`), ["Linux", "Windows"]);
    const included =
      "    strategy:\n      matrix:\n        include:\n          - target: { os: macos-14 }\n          - target: { os: ubuntu-latest }\n";
    assert.deepEqual(systems(`${included}    runs-on: \${{ matrix.target.os }}\n`), [
      "macOS",
      "Linux",
    ]);
    assert.deepEqual(systems("    runs-on: ${{ inputs.os }}\n"), undefined);
  });

  it("refuses a file that is no workflow", () => {
    for (const text of ["a: b", "on: push\njobs: [a]", "on: push\njobs:\n  a: b"])
      assert.throws(() => readWorkflow(text), Error, text);
  });
});
