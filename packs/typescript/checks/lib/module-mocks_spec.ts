import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { cases, outcomeOf } from "./check-cases.ts";
import { fakeTree } from "./fake-tree.ts";
import { checkModuleMocks } from "./module-mocks.ts";

describe("checkModuleMocks", () => {
  const spec = "src/tax_spec.ts";

  cases(checkModuleMocks, spec, "fault", [
    `import { vi } from "vitest"; vi.mock("./rates.ts");`,
    `vi.mock("../rates.ts", () => ({}));`,
    `vi.doMock(import("./rates.ts"));`,
    `import { vi as v } from "vitest"; v.mock("./rates.ts");`,
    `jest\n  .mock("./rates");`,
    `import { jest } from "@jest/globals"; jest.unstable_mockModule("./rates.js", make);`,
    `jest.mock<typeof import("./rates")>("./rates");`,
    `jest.mock("@/rates");`,
    `import { mock } from "bun:test"; mock.module("./rates.ts", () => ({}));`,
    `import { mock } from "node:test"; mock.module("./rates.ts");`,
    `import test from "node:test"; test("a", (t) => { t.mock.module("./rates.ts"); });`,
  ]);

  cases(checkModuleMocks, spec, "question", [
    `vi.mock("axios");`,
    `import { mock } from "bun:test"; mock.module("node:fs", () => ({}));`,
    `vi.mock(path);`,
    `vi.mock("./rates.ts", { spy: true });`,
  ]);

  cases(checkModuleMocks, spec, "nothing", [
    `// vi.mock("./rates.ts")`,
    `say('vi.mock("./rates.ts")');`,
    `const rates = { find: vi.fn() }; total(rates);`,
    `import { mock } from "bun:test"; const find = mock(() => 1);`,
    `gate.mock("./rates.ts");`,
    `import { mock } from "./help.ts"; mock.module("./rates.ts");`,
  ]);

  it("does not apply without tests", () =>
    assert.equal(
      outcomeOf(checkModuleMocks, { "src/tax.ts": "vi.mock('./a')" }),
      "not applicable",
    ));

  it("looks in the files that help tests too", () => {
    const verdict = checkModuleMocks(
      fakeTree({ [spec]: "", "test/setup.ts": `\nvi.mock("../src/rates.ts");` }),
    );
    assert.deepEqual(verdict.locations, [{ path: "test/setup.ts", line: 2 }]);
  });
});
