import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { codeOnly, commentsOf, importsOf, pieces } from "./source-text.ts";

const strings = (source: string): string[] =>
  pieces(source).flatMap((piece) => (piece.kind === "string" ? [piece.text] : []));

describe("pieces", () => {
  it("does not take the glob in a string for a comment", () =>
    assert.deepEqual(strings(`a("src/*.ts"); b('**/*_spec.ts') /* "no" */`), [
      "src/*.ts",
      "**/*_spec.ts",
    ]));

  it("drops what is in comments", () =>
    assert.deepEqual(strings(`// "one"\n/* "two"\n"three" */ "four"`), ["four"]));

  it("takes the escapes out of a string", () =>
    assert.deepEqual(strings(String.raw`"_spec\\.ts$" 'it\'s'`), [String.raw`_spec\.ts$`, "it's"]));

  it("ends a string without a closing quote at the line", () =>
    assert.deepEqual(strings(`<p>Don't</p>\n"next"`), ["t</p>", "next"]));

  it("reads a regular expression with quotes and slashes in it", () =>
    assert.deepEqual(pieces(String.raw`x = /a\/["'/]b/i;`), [
      { kind: "code", text: "x = " },
      { kind: "regex", text: String.raw`a\/["'/]b`, flags: "i" },
      { kind: "code", text: ";" },
    ]));

  it("does not take a division for a regular expression", () =>
    assert.deepEqual(pieces("a / b / c"), [{ kind: "code", text: "a / b / c" }]));

  it("says that the value of a template with a hole is not known", () =>
    assert.deepEqual(
      pieces("`a${b}`").map((piece) => piece.kind),
      ["template"],
    ));

  it("finds nothing in an empty file", () => assert.deepEqual(pieces(""), []));
});

describe("importsOf", () => {
  const specifiers = (source: string): string[] => importsOf(source).map((one) => one.specifier);

  it("finds every way to load a module", () =>
    assert.deepEqual(
      specifiers(`import a from "a";
import "b";
export * from 'c';
const d = await import("d");
const e = require("e");
vi.mock("f");`),
      ["a", "b", "c", "d", "e", "f"],
    ));

  it("keeps what is imported, over more than one line", () =>
    assert.match(
      importsOf(`import x from "x";\nimport {\n  test,\n} from "y";`)[1]?.clause ?? "",
      /^import \{\s+test,\s+\} from $/,
    ));

  it("finds none in comments and in other strings", () =>
    assert.deepEqual(specifiers(`// import a from "a"\nsay("from"); const from = "b";`), []));
});

describe("codeOnly", () => {
  it("empties strings", () => assert.equal(codeOnly("a(`\ndescribe(`)"), 'a("")'));
});

describe("commentsOf", () => {
  it("gives the comments with their lines, and not what looks like one in a string", () =>
    assert.deepEqual(commentsOf('a; // one\n"// no"; /* two\n */ b'), [
      { text: "// one", line: 1 },
      { text: "/* two\n */", line: 2 },
    ]));
});
