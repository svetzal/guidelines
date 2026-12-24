import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { parseYaml, type Yaml } from "./yaml.ts";

/** The value as plain JavaScript, without the lines. */
function plain(node: Yaml): unknown {
  if (node.kind === "text") return node.text;
  if (node.kind === "list") return node.items.map(plain);
  return Object.fromEntries([...node.entries].map(([key, value]) => [key, plain(value)]));
}

const read = (...lines: string[]): unknown => plain(parseYaml(lines.join("\n")));

describe("parseYaml", () => {
  it("reads maps and lists by their indentation", () =>
    assert.deepEqual(
      read(
        "on: push",
        "jobs:",
        "  a:",
        "    steps:",
        "    - run: x",
        "      if: y",
        "    -",
        "      run: z",
      ),
      { on: "push", jobs: { a: { steps: [{ run: "x", if: "y" }, { run: "z" }] } } },
    ));

  it("leaves out comments, and keeps a # that is a part of the text", () =>
    assert.deepEqual(read("# no", "a: b # no", "", "c: d#e", 'f: "g # h" # no'), {
      a: "b",
      c: "d#e",
      f: "g # h",
    }));

  it("reads blocks of text as they are, with comments and empty lines", () =>
    assert.deepEqual(read("a: |", "  one", "", "    two # yes", "  three", "b: >-", "  x", "  y"), {
      a: "one\n\n  two # yes\nthree",
      b: "x\ny",
    }));

  it("reads lists and maps on one line, and over several", () =>
    assert.deepEqual(
      read("a: [x, 'y, z', \"w\"]", "b: { c: d, e: [f] }", "g: [", "  h, # no", "  i", "]"),
      {
        a: ["x", "y, z", "w"],
        b: { c: "d", e: ["f"] },
        g: ["h", "i"],
      },
    ));

  it("keeps an expression of GitHub in one piece", () =>
    assert.deepEqual(read("a: ${{ matrix.os }}", "b: [${{ matrix.os }}, x]"), {
      a: "${{ matrix.os }}",
      b: ["${{ matrix.os }}", "x"],
    }));

  it("joins a plain text that goes on over the next lines", () =>
    assert.deepEqual(read("a: one", "  two", "b: c"), { a: "one two", b: "c" }));

  it("takes a list of lists", () => assert.deepEqual(read("- - a", "  - b"), [["a", "b"]]));

  it("knows the line of each value, and the first line of a block of text", () => {
    const document = parseYaml("a: b\nc: |\n  d");
    assert.ok(document.kind === "map");
    assert.deepEqual([document.entries.get("a")?.line, document.entries.get("c")?.line], [1, 3]);
  });

  for (const text of [
    "a: &b c",
    "a: *b",
    "a: !tag b",
    "<<: b",
    "a:\n\tb: c",
    "a: b: c",
    "a: [b",
    'a: "b',
    "a: b\n   c: d",
    "a: b\na: c",
    "? a\n: b",
    "a: b\n---\nc: d",
  ])
    it(`refuses ${JSON.stringify(text)}`, () => assert.throws(() => parseYaml(text)));
});
