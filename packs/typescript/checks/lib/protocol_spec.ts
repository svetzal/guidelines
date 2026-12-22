import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { parseRequest, Refusal, validateConfig } from "./protocol.ts";

const CHECK = "colocate-tests-with-modules";

describe("parseRequest", () => {
  it("reads the workspace and the settings, in any order", () => {
    const { workspace, config } = parseRequest([CHECK, "--config", "c.json", "--workspace", "w"]);
    assert.deepEqual({ workspace, config }, { workspace: "w", config: "c.json" });
  });

  it("does not need settings", () =>
    assert.equal(parseRequest([CHECK, "--workspace", "w"]).config, undefined));

  for (const words of [
    [],
    ["other", "--workspace", "w"],
    [CHECK],
    [CHECK, "--workspace"],
    [CHECK, "--root", "w"],
  ])
    it(`refuses ${JSON.stringify(words)}`, () => assert.throws(() => parseRequest(words), Refusal));
});

describe("validateConfig", () => {
  it("takes an empty object", () => assert.doesNotThrow(() => validateConfig("c.json", "{}")));
  for (const text of ["", "[]", "null", "1"])
    it(`refuses ${JSON.stringify(text)}`, () =>
      assert.throws(() => validateConfig("c.json", text), Refusal));
});
