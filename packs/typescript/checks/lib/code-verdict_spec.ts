import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { checkClaimedData } from "./claimed-data.ts";
import { productionFiles } from "./code-verdict.ts";
import { fakeTree } from "./fake-tree.ts";

const FAULT = "const a = JSON.parse(text) as Config;";
const UNREADABLE = `${FAULT}\nf(a]`;

describe("judgeCode", () => {
  it("reports nothing from a file that it may misread, and asks a reader to look there", () => {
    const verdict = checkClaimedData(fakeTree({ "src/a.ts": UNREADABLE }));
    assert.equal(verdict.followed, null);
    assert.deepEqual(verdict.locations, []);
    assert.deepEqual(verdict.to_judge?.[0]?.locations, [{ path: "src/a.ts", line: 2 }]);
    assert.match(
      verdict.evidence.join("\n"),
      /cannot read 1 file .*src\/a\.ts:2 \(\] closes nothing\)/,
    );
  });

  it("names such a file beside a fault in another one", () => {
    const verdict = checkClaimedData(fakeTree({ "src/a.ts": UNREADABLE, "src/b.ts": FAULT }));
    assert.equal(verdict.followed, false);
    assert.deepEqual(verdict.locations, [{ path: "src/b.ts", line: 1 }]);
    assert.match(verdict.evidence.join("\n"), /cannot read 1 file/);
  });

  it("does not ask about such a file when it holds nothing that the check looks for", () =>
    assert.equal(checkClaimedData(fakeTree({ "src/a.ts": "f(a]" })).applicable, false));
});

describe("productionFiles", () => {
  it("leaves out tests, their help, settings and what tools write", () =>
    assert.deepEqual(
      productionFiles(
        fakeTree(
          Object.fromEntries(
            ["a.ts", "a_spec.ts", "a.d.ts", "a.min.js", "a.stories.tsx", "vite.config.ts"]
              .concat(["e2e/a.ts", "test-support/a.ts", "testing/a.ts", "src/latest/a.ts"])
              .map((path) => [path, ""]),
          ),
        ),
      ),
      ["a.ts", "src/latest/a.ts"],
    ));
});
