import assert from "node:assert/strict";
import { describe, it } from "node:test";
import {
  callsOf,
  declaredBefore,
  endOfType,
  fullName,
  functionsAtTop,
  importedNames,
  type Range,
  readSyntax,
  returnedValues,
  type Syntax,
  textAt,
} from "./syntax.ts";

const read = (source: string, path = "a.tsx"): Syntax => readSyntax(path, source);
const shown = ({ tokens }: Syntax, [from, to]: Range): string =>
  tokens
    .slice(from, to)
    .map(({ text }) => text)
    .join(" ");

describe("readSyntax", () => {
  it("knows the line of a token, and where a doubt is", () => {
    const syntax = read("a\nb('\n");
    assert.equal(syntax.lineOf(1), 2);
    assert.deepEqual(syntax.doubt, { line: 2, why: "a string is not closed" });
  });
});

describe("callsOf", () => {
  const names = (source: string): string[] =>
    callsOf(read(source)).map((call) => call.names.join("."));

  it("finds calls by all of their names", () =>
    assert.deepEqual(names("a(); b.c(); this.d.e(); f?.g?.(); h<T, U[]>();"), [
      ...["a", "b.c", "this.d.e", "f.g", "h"],
    ]));

  it("marks a call on another value", () => assert.deepEqual(names("a().b()"), ["a", ".b"]));

  it("finds none where something is declared, made or asked", () =>
    assert.deepEqual(
      names(
        `function a() {} class B { c() {} async d(): E {} } if (f) {} new G(); interface H { i(): void }`,
      ),
      [],
    ));

  it("takes a call in a condition for one", () => assert.deepEqual(names("a ? b(c) : d"), ["b"]));

  it("gives the arguments", () => {
    const syntax = read("a({ b, c }, [d, e], f)");
    const args = callsOf(syntax)[0]?.args.map((arg) => shown(syntax, arg));
    assert.deepEqual(args, ["{ b , c }", "[ d , e ]", "f"]);
  });
});

describe("endOfType", () => {
  for (const type of [
    "string",
    "A.B<C, D[]>",
    "{ a: string }[]",
    "[a: A, b?: B]",
    "A | undefined",
    "| A | B",
    "(a: A) => B | C",
    "new () => A",
    "<T>(a: T) => T",
    "keyof typeof a",
    "readonly string[]",
    "A extends B ? C : D",
    "a is B",
    "`a${B}`",
    '"a" | -1',
    "import('a').B",
    "A['b']",
  ])
    it(`reads ${type}`, () => {
      const syntax = read(`${type} ; b`, "a.ts");
      const end = endOfType(syntax, 0) ?? -1;
      assert.equal(textAt(syntax, end), ";");
    });

  it("finds none in what is no type", () => assert.equal(endOfType(read(") a"), 0), undefined));
});

describe("importedNames", () => {
  const imported = (source: string): Record<string, string> =>
    Object.fromEntries(importedNames(read(source)));

  it("knows every way to import", () =>
    assert.deepEqual(
      imported(`import a, { b, c as d, type E } from "one";
import * as f from "node:two";
const g = require("three");
const { h, i: j } = await import("four");`),
      {
        ...{ a: "one", b: "one#b", d: "one#c", E: "one#E", f: "two" },
        ...{ g: "three", h: "four#h", j: "four#i" },
      },
    ));

  it("gives a call its full name", () => {
    const names = new Map([
      ["cp", "child_process"],
      ["run", "child_process#spawn"],
    ]);
    assert.equal(fullName(["cp", "exec"], names), "child_process#exec");
    assert.equal(fullName(["run"], names), "child_process#spawn");
    assert.equal(fullName(["globalThis", "Bun", "spawn"], names), "Bun.spawn");
  });
});

describe("declaredBefore", () => {
  const declared = (source: string) => {
    const syntax = read(source);
    const value = syntax.tokens.findIndex(({ text }) => text === "value");
    return declaredBefore(syntax, value);
  };

  it("finds the name, the type and the keys", () => {
    assert.equal(declared("const a = value")?.name, "a");
    assert.deepEqual(declared("let a: B<C> = value")?.type, [3, 7]);
    assert.deepEqual(declared("const { a, b: c } = value")?.keys, ["a", "b"]);
  });

  it("finds none when the value is a part, or for another name", () => {
    assert.equal(declared("const a = b + value"), undefined);
    assert.equal(declared("a = value"), undefined);
    assert.equal(declared("const a = 1; b = value"), undefined);
  });
});

describe("functionsAtTop", () => {
  const named = (source: string) => functionsAtTop(read(source));

  it("finds functions in every form", () =>
    assert.deepEqual(
      named(`function A() {}
const B = () => 1;
const C = async function (d) {};
const E = memo(function F() {});
const G = React.forwardRef<H, I>((j, ref) => null);
const K = l => l;
const M = 5;`).map(({ name }) => name),
      ["A", "B", "C", "E", "G", "K"],
    ));

  it("knows what is exported", () =>
    assert.deepEqual(
      named(
        `export function a() {} export default async function b() {} function c() {} function d() {} export { d };`,
      ).map(({ isExported }) => isExported),
      [true, true, false, true],
    ));

  it("knows when the type is said in another place", () =>
    assert.deepEqual(
      named(`const A: FC<P> = (p) => null;
const B = memo(forwardRef<C, P>((p, ref) => null));
export function d(a: string): string;
export function d(a: any) { return a; }
const E = (p) => null;`).map(({ hasTypeOfItsOwn }) => hasTypeOfItsOwn),
      [true, true, true, false],
    ));

  it("gives the type of the result", () => {
    const syntax = read("function a(): Promise<{ b: C }> { return d; }");
    const returns = functionsAtTop(syntax)[0]?.returns ?? [0, 0];
    assert.equal(shown(syntax, returns), "Promise < { b : C } >");
  });

  it("does not take the results of a function inside for its own", () => {
    const returned = (source: string): number => {
      const syntax = read(source);
      return functionsAtTop(syntax).flatMap((one) => returnedValues(syntax, one)).length;
    };
    assert.equal(returned("function a() { b(() => { return c; }); }"), 0);
    assert.equal(returned("function a() { if (b) { return c; } return; }"), 1);
    assert.equal(returned("const a = () => b"), 1);
  });
});
