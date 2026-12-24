import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { isOneOf, outputOf } from "./executables.ts";

describe("outputOf", () => {
  it("reads the file that Bun writes, or takes the name of the entry", () => {
    const output = (line: string): string => outputOf(line.split(" "));
    assert.equal(output("bun build src/cli.ts --compile --outfile=build/shop.exe"), "build/shop");
    assert.equal(output("bun build --compile --outfile build/shop src/cli.ts"), "build/shop");
    assert.equal(output("bun build --compile src/cli.ts"), "cli");
  });
});

describe("isOneOf", () => {
  it("knows the file from any folder, and an expression of GitHub", () => {
    assert.ok(isOneOf("./shop", ["build/shop"]));
    assert.ok(isOneOf("./dist/${{ matrix.a/b }}", ["${{ matrix.a/b }}"]));
    assert.ok(!isOneOf("shop", ["build/shop"]));
    assert.ok(!isOneOf("./other", ["build/shop"]));
  });
});
