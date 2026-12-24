import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { canHoldJsx, tokenize } from "./tokens.ts";

const texts = (source: string, holdsJsx = false): string[] =>
  tokenize(source, holdsJsx).tokens.map(({ text }) => text);
const kindsOf = (source: string, holdsJsx = false): string =>
  tokenize(source, holdsJsx)
    .tokens.map(({ kind, text }) => `${kind} ${text}`)
    .join(" | ");
const doubts = (source: string, holdsJsx = false): string[] =>
  tokenize(source, holdsJsx).doubts.map(({ why }) => why);

describe("tokenize", () => {
  it("tells words, numbers, strings and signs apart", () =>
    assert.equal(
      kindsOf(`const a = [1.5e-3, 'b'];`),
      "word const | word a | punct = | punct [ | number 1.5e-3 | punct , | string 'b' | punct ] | punct ;",
    ));

  it("keeps the signs of more than one character together", () =>
    assert.deepEqual(texts("a?.b ?? c => d === e++ ... f ? .5 : g"), [
      ...["a", "?.", "b", "??", "c", "=>", "d", "===", "e", "++", "..."],
      ...["f", "?", ".", "5", ":", "g"],
    ]));

  it("leaves the > of types apart", () =>
    assert.deepEqual(texts("Map<string, Set<A>>"), [
      ...["Map", "<", "string", ",", "Set", "<", "A", ">", ">"],
    ]));

  it("gives the comments, and not what looks like one in a string", () =>
    assert.deepEqual(
      tokenize(`"// no" /* one */ a // two`).comments.map(({ text }) => text),
      ["/* one */", "// two"],
    ));

  it("passes over the line that says what runs a program", () =>
    assert.deepEqual(texts("#!/usr/bin/env bun\na"), ["a"]));

  it("joins the two ends of a bracket", () => {
    const { tokens } = tokenize("f(a, [b])");
    assert.equal(tokens[1]?.partner, 7);
    assert.equal(tokens[7]?.partner, 1);
    assert.equal(tokens[4]?.partner, 6);
  });

  it("finds nothing in an empty file", () => assert.deepEqual(tokenize("").tokens, []));
});

describe("tokenize, for a template", () => {
  it("reads the code between the parts, and templates in there", () =>
    assert.equal(
      kindsOf("`a ${b(`c ${d}`)} e`;"),
      "template `a ${ | word b | punct ( | template `c ${ | word d | template }` | punct ) | template } e` | punct ;",
    ));

  it("joins the first and the last part", () =>
    assert.equal(tokenize("`${a}${b}`").tokens[0]?.partner, 4));

  it("does not end at a brace of the code in it", () =>
    assert.deepEqual(texts("`${{ a: 1 }.a}`").at(-1), "}`"));
});

describe("tokenize, for a /", () => {
  const regexes = (source: string): string[] =>
    tokenize(source).tokens.flatMap(({ kind, text }) => (kind === "regex" ? [text] : []));

  for (const source of [
    "x = /a b/g;",
    "f(/a b/g)",
    "return /a b/g;",
    "if (x) /a b/g.test(y);",
    "x => /a b/g",
    "if (x) { y() }\n/a b/g.test(z);",
    "!/a b/g.test(x)",
    "`${/a b/g}`",
  ])
    it(`reads a regular expression in ${JSON.stringify(source)}`, () => {
      assert.deepEqual(regexes(source), ["/a b/g"]);
      assert.deepEqual(doubts(source), []);
    });

  it("does not end one at a / in a class", () =>
    assert.deepEqual(regexes(String.raw`x = /[/"\]]\//;`), [String.raw`/[/"\]]\//`]));

  for (const source of [
    "a / b / c",
    "x++ / 2 / y",
    "x-- / 2 / y",
    "f(x) / 2 / y",
    "a[0] / 2 / y",
    "x! / 2 / y",
    "this.return / 2 / y",
    "`a` / 2 / y",
    "x = { a: 1 } / 2 / y",
    "(await b) / 2 / y",
  ])
    it(`divides in ${JSON.stringify(source)}`, () => {
      assert.deepEqual(regexes(source), []);
      assert.deepEqual(doubts(source), []);
    });

  for (const source of ["of / 2 / y", "yield / 2 / y", "x = a ? b : { c } / 2 / y"])
    it(`is in doubt about ${JSON.stringify(source)}`, () =>
      assert.deepEqual(doubts(source), ["a / can divide or start a regular expression"]));
});

describe("tokenize, for JSX", () => {
  it("takes no code or string from the text of an element", () => {
    const source = `const a = <p>Don't say vi.mock("x") // here</p>; vi.mock("y");`;
    assert.deepEqual(doubts(source, true), []);
    assert.equal(
      kindsOf(source, true),
      'word const | word a | punct = | jsx <p | jsx > | jsx </p> | punct ; | word vi | punct . | word mock | punct ( | string "y" | punct ) | punct ;',
    );
  });

  it("reads the code in an element and in its attributes", () =>
    assert.equal(
      kindsOf(`<A.B c="d" {...e} f={g}>{h}<i /></A.B>`, true),
      'jsx <A.B | jsx c | jsx = | string "d" | punct { | punct ... | word e | punct } | jsx f | jsx = | punct { | word g | punct } | jsx > | punct { | word h | punct } | jsx <i | jsx /> | jsx </A.B>',
    ));

  it("joins the ends of an element", () =>
    assert.equal(tokenize("<a><b/></a>", true).tokens[0]?.partner, 4));

  for (const source of [
    "<></>",
    "<><a /></>",
    `<a title="it's\nfine" />`,
    "<Select<Option> value={x} />",
    "x && <a>{y ? <b/> : null}</a>",
    "<a icon=<b /> />",
    "<a /* one */ b // two\n />",
    "<a>{/* it's */}</a>",
  ])
    it(`has no doubt about ${JSON.stringify(source)}`, () => {
      assert.deepEqual(doubts(source, true), []);
      assert.ok(tokenize(source, true).tokens.some(({ kind }) => kind === "jsx"));
    });

  for (const source of [
    "const f = <T,>(a: T) => a;",
    "const f = <T extends B>(a: T) => a;",
    "const f = <T = {}>(a: T) => a;",
    "type F = <T>(a: T) => void;",
    "a < b && c > d",
    "f<A>(b)",
  ])
    it(`finds no element in ${JSON.stringify(source)}`, () => {
      assert.deepEqual(doubts(source, true), []);
      assert.ok(tokenize(source, true).tokens.every(({ kind }) => kind !== "jsx"));
    });

  it("finds none in a file that can have none", () =>
    assert.ok(tokenize("<A>b", false).tokens.every(({ kind }) => kind !== "jsx")));

  it("knows the files that can have it", () =>
    assert.deepEqual(["a.tsx", "a.jsx", "a.js", "a.mjs", "a.ts", "a.mts"].map(canHoldJsx), [
      ...[true, true, true, true, false, false],
    ]));
});

describe("tokenize, for what does not add up", () => {
  for (const [source, why] of [
    ["f(a", "a bracket is not closed with )"],
    ["f(a]", "] closes nothing"],
    ["a }", "} closes nothing"],
    [`"a\nb"`, "a string is not closed"],
    ["`a", "a template is not closed"],
    ["a /* b", "a comment is not closed"],
    ["<a b>c", "<a> is not closed"],
    ["<a><b></a>", "<b> is not closed"],
    ["<a ;/>", "this is no JSX that a check can read"],
    ["(".repeat(2000), "the brackets are nested too deep"],
  ] as const)
    it(`says so for ${JSON.stringify(source.slice(0, 20))}`, () =>
      assert.ok(doubts(source, true).includes(why), doubts(source, true).join()));
});
