import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { type Command, commandsOf, type Shell } from "./shell.ts";

const SH: Shell = { stopsAtFailure: false, stopsInPipes: false };
const ACTIONS: Shell = { stopsAtFailure: true, stopsInPipes: false };

const words = (script: string): string[] =>
  commandsOf(script, "", SH).map((command) => command.words.join(" "));
const effects = (script: string, shell = SH): string[] =>
  commandsOf(script, "", shell).map(({ words: [name], effect }) => `${name} ${effect.kind}`);
const folders = (script: string, start = ""): (string | undefined)[] =>
  commandsOf(script, start, SH)
    .filter(({ words: [name] }: Command) => name !== "cd")
    .map(({ folder }) => folder);

describe("commandsOf", () => {
  it("takes a script apart into its commands, without comments", () =>
    assert.deepEqual(words("a b && c # d\n# e\nf; g | h &"), ["a b", "c", "f", "g", "h"]));

  it("keeps what is quoted in one word", () =>
    assert.deepEqual(commandsOf(`echo "a && b" 'c; d' e\\ f`, "", SH)[0]?.words, [
      "echo",
      "a && b",
      "c; d",
      "e f",
    ]));

  it("goes on after a backslash at the end of a line, and knows the line of a command", () => {
    const [first, second] = commandsOf("a \\\n  b\nc", "", SH);
    assert.deepEqual([first?.words, first?.line], [["a", "b"], 0]);
    assert.deepEqual([second?.words, second?.line], [["c"], 2]);
  });

  it("leaves out where the output goes", () =>
    assert.deepEqual(words("a > b 2>&1 c >>d < e &> f"), ["a c"]));

  it("leaves out the text that a command reads", () =>
    assert.deepEqual(words("cat > f << 'EOF'\nnpm run lint\nEOF\nb"), ["cat", "b"]));

  it("keeps an expression of GitHub in one word", () =>
    assert.deepEqual(commandsOf("./${{ matrix.name }} --version", "", SH)[0]?.words, [
      "./${{ matrix.name }}",
      "--version",
    ]));

  it("finds the commands inside $( ), and does not know what becomes of them", () => {
    assert.deepEqual(words('x="$(a | b)"\nc $(d)'), ["a", "b", "x=$(a | b)", "d", "c $(d)"]);
    assert.deepEqual(effects("c $(d)"), ["d maybe", "c stops"]);
  });

  it("follows cd, and forgets the one of a subshell", () => {
    assert.deepEqual(folders("a; cd x && b; cd ../y; c"), ["", "x", "y"]);
    assert.deepEqual(folders("(cd x && a); b", "p"), ["p/x", "p"]);
    assert.deepEqual(folders("cd $X && a"), [undefined]);
  });

  it("refuses what it cannot take apart", () => {
    for (const script of ['a "b', "a $(b", "if a; then b", "a)", "for x in y; do z"])
      assert.throws(() => commandsOf(script, "", SH), Error, script);
  });
});

describe("the effect of a command that fails", () => {
  it("stops the script when it is the last one, or all before it have to pass", () =>
    assert.deepEqual(effects("a && b && c"), ["a stops", "b stops", "c stops"]));

  it("is lost when another command comes after it", () =>
    assert.deepEqual(effects("a; b\nc"), ["a ignored", "b ignored", "c stops"]));

  it("stops a shell that stops at each failure", () => {
    assert.deepEqual(effects("a; b\nc", ACTIONS), ["a stops", "b stops", "c stops"]);
    assert.deepEqual(effects("set -e\na\nb").slice(1), ["a stops", "b stops"]);
    assert.deepEqual(effects("set +e\na\nb", ACTIONS).slice(1), ["a ignored", "b stops"]);
  });

  it("is lost in a list of && that is not the last, even in such a shell", () =>
    assert.deepEqual(effects("a && b\nc", ACTIONS), ["a ignored", "b stops", "c stops"]));

  it("is lost before || when what follows passes", () => {
    for (const other of ["true", ":", "echo failed", "exit 0"])
      assert.equal(effects(`a || ${other}`, ACTIONS)[0], "a ignored", other);
  });

  it("stops when what follows || fails too", () => {
    for (const other of ["exit 1", "false", "{ echo no; exit 1; }", "(echo no && exit 2)"])
      assert.equal(effects(`a || ${other}`, ACTIONS)[0], "a stops", other);
    assert.equal(effects("a || b", ACTIONS)[0], "a maybe");
  });

  it("is lost in a pipe, unless the shell looks at every part", () => {
    assert.deepEqual(effects("a | tee log", ACTIONS), ["a ignored", "tee stops"]);
    assert.deepEqual(effects("set -o pipefail\na | b").slice(1), ["a stops", "b stops"]);
    assert.deepEqual(effects("set -euo pipefail\na | b").slice(1), ["a stops", "b stops"]);
  });

  it("is lost in the background, unless the script waits", () => {
    assert.equal(effects("a & b")[0], "a ignored");
    assert.equal(effects("a & b; wait")[0], "a maybe");
  });

  it("is not known inside if, loops, cases and functions, and where the script reads $?", () => {
    assert.deepEqual(effects("if a; then b; else c; fi"), ["a maybe", "b maybe", "c maybe"]);
    assert.deepEqual(effects("for x in 1 2; do a $x; done"), ["a maybe"]);
    assert.deepEqual(effects("while a; do b; done"), ["a maybe", "b maybe"]);
    assert.deepEqual(effects("case $x in a|b) c ;; *) d ;; esac"), ["c maybe", "d maybe"]);
    assert.deepEqual(effects("f() { a; }\nf"), ["a maybe", "f stops"]);
    assert.deepEqual(effects("a\ncode=$?\nexit $code")[0], "a maybe");
    assert.equal(effects("! a")[0], "a maybe");
    assert.deepEqual(effects("[[ -n $x && a ]] && b"), ["[[ stops", "b stops"]);
  });
});
