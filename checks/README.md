# Validators

Codified validators for intent records. An intent record may declare, as an
evidence entry, an executable that decides from source alone whether a project
holds the intent. The verifier that runs them is `assay`, part of
[Alloy](https://github.com/svetzal/alloy). This file is the authoritative protocol. Nothing here asks a model,
reads an agent transcript, touches the network, or reads the clock, so a verdict
is reproducible wherever the code and this tree are copied.

## Layout

```
checks/
  README.md              this file
  calibrate.py           the calibration gate (see below)
  lib/adherence/         one plain Python package, standard library only (3.11+)
    predicates.py        the traversals checks share: symbol use, containment,
                         construct shape, declared tool config
    rust_tests.py        what Rust test code does: which tests can fail, and what
                         they reach outside their own process
    rust_messages.py     what the messages in Rust source say: stated reasons,
                         diagnostic prints, and named fields
    checks.py            one check per intent, and the CHECKS map from intent
                         key to check
    workspace.py         a finished workspace partitioned into production and
                         test modules
    runner.py            the shared entry: parse the protocol arguments, run one
                         check, print one verdict
    rustfacts.py         locating (and on a miss, building) the Rust fact
                         extractor
  rust/<slug>.py         one executable entry point per Rust validator
  python/<slug>.py       one executable entry point per Python validator
  rustfacts/             the syn-based fact extractor, a standalone crate
  fixtures/<language>/<set>/
    expected.json        per-validator expected verdicts and the config the
                         validators receive
    <arm>/               a workspace fixture, e.g. pass/ and fail/
  fixtures/rust/rate-card/           the three exercise sets: one Rust,
  fixtures/python/fx-settlement/     two Python, each a reference solution
  fixtures/python/probe-fanout/      (pass/) and an untouched skeleton (fail/)
```

Each entry point is a few lines: it puts `lib/` on `sys.path` and calls
`runner.main(<intent key>, <language>)`. The slug matches the record file name,
so `checks/rust/put-gateways-at-effect-boundaries.py` validates
`intents/craftsperson/rust/put-gateways-at-effect-boundaries.toml`. A general
intent can have a validator for a language too. Its key has no language in it, so
`checks/rust/test-observable-behavior.py` validates
`intents/craftsperson/test-observable-behavior.toml`. Where a language record has
the same slug as its general intent, the entry point belongs to the language
record.

## Declaring a validator on a record

```toml
evidence = [
  { type = "architecture_review", description = "...", required = true },
  { type = "static-check", language = "rust", run = "checks/rust/put-gateways-at-effect-boundaries.py", description = "A project-owned gateway trait is declared, implemented by a concrete adapter, and depended upon by at least one module that performs no I/O.", required = true },
]
```

`run` is relative to the repository root. `language` is the source language the
validator reads; the verifier runs the entries matching the languages it detects
in each project of the codebase (see below). `description` is what an agent sees,
because it goes into the guidance — so write it as the observable expectation the
check enforces, not as "runs a script". `required` decides whether a failing
verdict fails the verification run.

## Invocation protocol

The verifier runs each validator as a subprocess, from the repository root:

```text
<repository-root>/checks/<language>/<slug>.py --workspace <project-folder> --config <json-file>
```

`--workspace` is the folder of one project: the outermost folder of the codebase
in which `ecosystems.toml` recognizes the validator's language. That is often the
root, and can be a folder such as `apps/shop`. The validator reads that folder and
what is below it. When a codebase has several such folders beside each other, the
verifier runs the validator once for each, and puts the verdicts together: the
intent is held only when each of them that it applies to holds it. Lists, maps and
counts of the same signal name are added up. All of them get the same `--config`.

`--config` names a JSON file holding the intent's block from the project's
`assay.toml` (an empty object when there is none). The validator writes exactly
one JSON document to stdout and exits 0:

```json
{
  "applicable": true,
  "followed": false,
  "signals": { "declared_traits": {}, "effectful_modules": ["src/http.rs"] },
  "evidence": ["no gateway trait is declared"],
  "locations": [{ "path": "src/http.rs", "line": 14 }]
}
```

- `applicable` — whether the condition the intent governs arose at all. A
  conditional intent whose condition never arose is *not applicable*, never a
  failure, and leaves the adherence denominator.
- `followed` — whether the code holds the intent, when applicable: `true`,
  `false`, or `null`. `null` with `"applicable": true` means that the check found
  nothing wrong, and cannot show that the intent is held (see below).
- `signals` — the raw facts behind the verdict, so a false verdict shows what
  was and was not found.
- `evidence` — short human-readable observations.
- `locations` — where the observations were made, as workspace-relative paths
  with an optional one-based line, so the verifier can render `path:line`
  diagnostics the way a linter does. A check with no natural location leaves
  it empty. The verifier records a location relative to the root of the codebase,
  and the `where` of an item in a signal list too.

### When a check cannot show that an intent is held

Many checks only look for faults. A check can find a test that asserts nothing. It
cannot tell whether the other tests assert the behavior that matters. If such a
check answered `true`, a reader would take "no fault found" for proof. So it
answers one of these:

- `"followed": false`, when it found a fault. One fault refutes the intent.
- `"followed": null`, when it found none.

With `null`:

- `evidence` has at least one plain sentence that says what was found and what a
  check cannot judge. It must not be empty, because it is all the reader gets.
- `locations` is empty. A location points at an observation to act on, and there
  is none.
- `signals` holds the raw facts, as for any verdict.

A verifier must not count `null` as held or as a violation. A validator answers
`true` only when what it reads is the whole of what the intent asks.

```json
{
  "applicable": true,
  "followed": null,
  "signals": { "tests": 212, "tests_that_assert_nothing": [] },
  "evidence": [
    "each of the 212 test(s) can fail on an outcome",
    "A check cannot tell whether a test asserts the behavior that matters, or only how the code is built."
  ],
  "locations": []
}
```

### When there is no verdict

Anything else — the fact extractor cannot be built, the workspace is
unreadable, the config lacks a key the check needs — is a nonzero exit with the
reason as the first line of stderr. The verifier records that intent as
*unchecked*. A validator never prints a verdict it did not compute, and
everything diagnostic goes to stderr; stdout is the verdict alone.

A check that needs a setting the project has not supplied raises
`MissingSetting` with one plain sentence that says what the check needs and
names the setting. The runner prints that sentence as it stands.

Config keys the current checks read: `business_rule_pattern` and
`business_rule_minimum_matches` (which literals mark a project's business rules,
for the functional-core checks and the Python gateway-mocking check, which give
no verdict without the pattern), `package` (the project's package name). Two
more are harness affordances: `rustfacts_binary` (see below) and
`baseline_root`, a workspace whose public items are subtracted so only new work
is scored — the benchmark passes the untouched scenario skeleton. Both do
nothing when absent.

## Two rules that read messages

### A reason why the code cannot fail

`use-results-for-recoverable-library-errors` allows `.expect("..")` and
`unreachable!("..")` outside test code when the message states why the code cannot
fail: "ListRowJson is serializable", "non-empty, checked above". Every other
`expect`, `unwrap`, `unreachable!`, `panic!`, `todo!` and `unimplemented!` is a
finding. A message states no reason when:

- it is empty, or is one word
- it starts by naming a failure: "failed to", "could not", "unable to", "cannot",
  "invalid", "missing", "unexpected" and the like ("cannot fail" and "cannot be"
  state a reason)
- it ends by naming one, as in "weight not found" or "lock poisoned"
- it is not written in place. A reader should not have to look up a constant to
  learn why a line is safe. The text of a `format!` counts, without its
  placeholders.

The check reads the form of the message only. So `signals.stated_invariants` lists
each place it accepted, and the evidence says how many there are. Whether the
reasons are true is for a reader to judge, and so the check never answers `true`.
It also does not see an `unwrap` inside the arguments of a macro in production
code.

### A diagnostic message

`use-structured-tracing` asks where diagnostic messages go. `conventions/cli-ux.md`
section 6 tells them apart from the output of a command and from notices to the
person who runs it. In a package that builds a program, and in the workspace
libraries that such a package depends on, a print is a finding only when it is
`dbg!` or its text has a log tag: `[debug]` (or another level in brackets),
`DEBUG:`, `debug:`, `trace:`, `INFO:`, `WARN:`. A line that starts with `warning:`,
`error:` or `info:` is a notice.

In any other library every print is a finding, except a `cargo:` line for a build
script. Such a library cannot know who reads the output of its caller. In a sample
of 400 published crates, 19 libraries print in production code, and in most of them
the prints are diagnostic messages.

Messages sent through the `log` crate are findings, and so are trace events when all
of them put their data in the text and none has a named field. When nothing is
found the answer is `null`: a check cannot tell which operations are worth tracing.

## The `rustfacts` helper binary

Python's `ast` does not read Rust, so the Rust checks take their facts — item
shapes, call sites, macro invocations, and the test scope each sits in — from
`rustfacts/`, a small `syn` binary that emits them as JSON. It carries no
judgement; every verdict is in `checks.py`.

### What counts as test code

`src/modules.rs` follows the `mod name;` declarations from each crate root the
way the compiler does: `name.rs` or `name/mod.rs`, `#[path]`, and declarations
inside inline modules. Test scope passes from a declaration to the file it loads
and to everything that file declares. The rules are:

- `#[cfg(...)]` is test scope when its predicate needs a test build: `test`, and
  `all(test, ...)`. `not(test)` is production. `any(test, ...)` is test scope
  only when each alternative is. A feature with `test`, `tests` or `testing` as
  a word in its name, such as `test-support`, counts as one.
  `any(test, feature = "std")` is production, because a shipped build can have
  `std` on.
- The attribute counts on any item, on an `impl` member, on a trait member, and
  as `#![cfg(test)]` at the top of a file. A `#[test]` function counts too.
- Files under a crate's `tests/`, `benches/` and `examples/`, and what only they
  declare, are not production.
- A file that both a test and a production declaration load is production. So is
  a file that no declaration reaches, for example one declared inside a macro.

Each file in the fact document carries `in_test_scope`, and `test_spans` gives
the lines of the test-gated items in a production file. Checks that search the
text read `production_source`, which leaves those lines out.

### What is read from test code only

Most of what a test does sits in the arguments of a macro, such as
`assert!(parse("").is_err())`, and `syn` leaves those arguments as tokens. In test
scope the extractor parses them as far as they are ordinary Rust, so the calls in
them are in `calls` like any other. It also emits:

- `tries`: each `?`.
- `asserted_errors`: each assertion that says only that a result is an error,
  with the expression it is about, the function that gave the result, and whether
  the test uses that expression anywhere else.
- `tail` and `empty_signature` on a function: the expression that gives its value,
  and the signature of one with an empty body.

### The checks on tests

These look for faults a reader would agree with. Where the facts leave a doubt,
they report nothing.

- `test-observable-behavior`: a test that cannot fail on an outcome. An assertion
  macro, a function or method whose name has `assert` in it, a panic, an `unwrap`,
  an `expect`, a `?`, a returned `Result` and `#[should_panic]` all count as
  asserting. So does a helper in the test code of the crate that does one of these,
  a double that panics when it is called, and a call that tests a trait bound. A
  macro from another package counts too, because it cannot be read. A test that
  only shows that the code compiles or does not panic is a finding.
- `cover-edge-cases-and-failure-paths`: an assertion that accepts any failure. A
  custom message does not count as a look at the error. An error type of `()` has
  nothing to look at. Neither has an `Err` that only says that something is not
  there, such as the one from `try_recv`.
- `use-purpose-specific-test-layers`: a call from a test under `src` that reaches
  outside its own process. The call counts when its full path, read through the
  imports, is one of the paths in `RUST_IO_SYMBOLS`, a tool such as `tempfile`, the
  clock, a sleep or a source of randomness. A method call does not count, because
  nothing says whether `files.write(..)` is a disk or a fake. A test with
  `#[ignore]` is not in the fast layer. In `signals`, `implementation_does_too`
  says whether the production code of the same file reaches the same thing, as it
  does when a gateway has its own tests.

The extractor has its own tests. Run them after a change to it:

```bash
cargo fmt --check --manifest-path checks/rustfacts/Cargo.toml
cargo clippy --locked --all-targets --manifest-path checks/rustfacts/Cargo.toml -- -D warnings
cargo test --locked --manifest-path checks/rustfacts/Cargo.toml
```

Validators must not build inside this tree. The verifier may run them from a
scratch copy of a pinned revision, where a `target/` directory is wasted work
and pollutes stale detection. `lib/adherence/rustfacts.py` finds the binary in
this order:

1. `RUSTFACTS_BINARY` in the environment;
2. `rustfacts_binary` in the `--config` document (the benchmark passes this);
3. a content-addressed cache,
   `${XDG_CACHE_HOME:-~/.cache}/guidelines-checks/rustfacts/<digest>/release/rustfacts`,
   where `<digest>` is a SHA-256 over `Cargo.toml`, `Cargo.lock`, and every
   file under `src/`, sorted by path. On a miss it runs
   `cargo build --release --locked --manifest-path checks/rustfacts/Cargo.toml --target-dir <that directory>`
   and puts cargo's output on stderr if the build fails. A build that works
   writes nothing, so the first line of stderr stays the check's own reason.

Same helper source, same digest, same binary, same facts, wherever the tree was
copied. A change to the helper's source changes the digest and triggers one
rebuild. `--locked` means a `Cargo.toml` edit must land with its `Cargo.lock`.

## Calibration

A validator that cannot fail measures nothing. Every validator ships with at
least one good workspace fixture (`followed` is `true` or `null`) and one that it
refutes (`followed` is `false`), in the language it validates, under
`fixtures/<language>/<set>/`. The set's `expected.json` names, per validator
slug and per fixture arm, the verdict fields that must hold, plus the
`check_config` the validators receive:

```json
{
  "check_config": { "business_rule_pattern": "...", "package": "ratecard" },
  "validators": {
    "prefer-fakes-at-boundaries": {
      "pass": { "applicable": true, "followed": null },
      "fail": { "applicable": true, "followed": false }
    }
  }
}
```

An arm whose validator must refuse names the first line of stderr instead of
verdict fields. It is green when the validator exits nonzero with exactly that
line and writes nothing to stdout:

```json
{ "undecided": { "unchecked": "This check needs to know ..." } }
```

The gate:

```bash
python3 checks/calibrate.py
```

runs every validator over every fixture arm through the same argv the verifier
uses, asserts the expected verdict, runs each twice and requires byte-identical
stdout, prints a table, and exits nonzero on any mismatch. The table shows a `null`
verdict as `unproven`. The gate also fails a `null` verdict that has no evidence or
has a location, and a validator that has no fixtures or whose fixtures do not
expect both a good arm and a refuted one. A validator change is not done until calibration is green.

Three fixture sets are the reference solution (`pass/`) and the
untouched skeleton (`fail/`) of a context-mixer benchmark exercise, one set per
exercise:

- `fixtures/rust/rate-card/` — 10 Rust validators; `pass/` 4 of 10 followed, and
  the other 6 look only for faults and find none. `fail/` 0 of 6 followed, the
  check on tracing finds nothing to judge, and the 3 checks that need tests to
  read are not applicable.
- `fixtures/python/fx-settlement/` — 8 Python validators (structure, naming,
  typing); `pass/` 8 of 8 followed, `fail/` 0 of 8 followed.
- `fixtures/python/probe-fanout/` — 8 Python validators (concurrency and
  resource lifetime); `pass/` 8 of 8 followed, `fail/` 0 of 7 followed with
  `interface-checked-mocks` not applicable, since a skeleton with no tests has
  no doubles to spec.

Other sets each pin one behaviour of the checks:

- `fixtures/rust/workspace-lints/`: a lint policy shared by a Cargo workspace.
- `fixtures/rust/no-rule-pattern/` and `fixtures/python/no-rule-pattern/`: the
  checks that need `business_rule_pattern` say so when a project states none.
- `fixtures/rust/test-modules/`: test modules in files of their own. In `pass/`
  every unwrap is in code that only tests load, and one test writes a real file. In `fail/` the files look like
  test code and ship, and what would hold the intents is only in tests.
- `fixtures/rust/effect-facts/`: which files reach outside the process. A
  grouped `use std::{fs, ...}` does. An `ExitCode` and a file's own method named
  `open` do not.
- `fixtures/rust/test-outcomes/`: the ways a test can fail, in `pass/`. In `fail/`,
  tests that run the code and cannot fail.
- `fixtures/rust/named-failures/`: the ways a test can say which failure it expects,
  in `pass/`. In `fail/`, the ways it can accept any.
- `fixtures/rust/fast-layer/`: in `pass/`, tests whose names and types sound like
  the outside world and reach none of it. In `fail/`, tests that do.
- `fixtures/rust/stated-reasons/`: in `pass/`, every `expect` and `unreachable!`
  says why the code cannot fail. In `fail/`, the messages name the failure, are
  empty, or are held somewhere else.
- `fixtures/rust/diagnostic-output/`: in `pass/`, a program that speaks to the
  person who runs it, next to a library that traces. In `fail/`, diagnostic
  messages that are printed or logged. In `interpolated/`, trace events with their
  data in the text. In `quiet/`, no diagnostic messages at all.
- `fixtures/python/mock-interfaces/`: a mock with the interface it stands for, and
  one without.

A skeleton arm that a conditional validator reads as not applicable is a
legitimate outcome for that arm: the fixture records `{"applicable": false}`. It is
neither the good arm nor the refuted one, so the gate still requires both from
other fixtures.

## Adding a validator

1. Write the check in `lib/adherence/checks.py` as `check_<name>(workspace,
   config)` returning `result(...)`, `unproven(...)` or `not_applicable(...)`, and
   map the intent key to it in `CHECKS`. Anything that would have to change per project belongs
   in `config`, not in the check.
2. Add `<language>/<slug>.py` from an existing entry point, `chmod +x`.
3. Add the `static-check` evidence entry to the intent record.
4. Add or extend a fixture set so the validator has a good arm and a refuted one,
   and record both in `expected.json`.
5. `python3 checks/calibrate.py` until green.
