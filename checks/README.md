# Validators

Codified validators for intent records. An intent record may declare, as an
evidence entry, an executable that decides from source alone whether a project
holds the intent. The verifier that runs them is `assay`, part of
[Alloy](https://github.com/svetzal/alloy). This file is the authoritative protocol. Nothing here asks a model,
reads an agent transcript, touches the network, or reads the clock, so a verdict
is reproducible wherever the code and this tree are copied.

The checks for one language are a pack. A pack needs only the toolchain of its own
language, and the POSIX tools of the system:

- The Elixir and Phoenix checks need the `elixir` command, and no Hex package or Mix
  project.
- The Python checks need Python 3.11 or newer, and no package.
- The Rust checks need `cargo`, with Rust 1.85 or newer.

## Layout

```
checks/
  README.md              this file
  calibrate.py           the calibration gate (see below)
  lib/adherence/         one plain Python package for the Python checks, standard
                         library only (3.11+)
    predicates.py        the traversals checks share: symbol use, containment,
                         construct shape, declared tool config
    checks.py            the checks, one per intent, and the CHECKS map from intent
                         key to check
    workspace.py         a finished workspace partitioned into production and test
                         modules
    runner.py            the shared entry: parse the protocol arguments, run one
                         check, print one verdict
  rust/<slug>.sh         one executable entry point per Rust validator
  rust/adherence/        the program behind them, a standalone crate
    run.sh               finds the program or builds it, and runs one check
    src/main.rs          reads the arguments, prints a verdict or a reason
    src/protocol.rs      one run: the arguments, the settings, the check, the document
    src/tree.rs          reads folders and files; the only code that touches the disk
    src/crates.rs        which folders are crates, and which files are read
    src/manifest.rs      what the `Cargo.toml` files say
    src/facts/           what a source file holds, read with `syn`
    src/workspace.rs, src/module.rs      the crates of a project, and one file
    src/functions.rs, src/assertions.rs  what test code does, and which tests can fail
    src/imports.rs, src/reach.rs         full paths of names, and what they reach
                                         outside the process
    src/reasons.rs, src/prints.rs        what messages say: stated reasons, diagnostic
                                         prints, and named fields
    src/checks/          the checks, one file for each intent
  python/<slug>.py       one executable entry point per Python validator
  elixir/<slug>.exs      one executable entry point per Elixir validator
  phoenix/<slug>.exs     one executable entry point per Phoenix validator
  elixir/lib/            the modules behind both, for Elixir 1.14 or newer
    start.ex             asks for an Elixir that is new enough, and loads the
                         modules that one check needs
    runner.ex            parse the protocol arguments, run one check, print one
                         verdict
    json.ex              reads and writes JSON
    verdict.ex           the shapes of the answers that a check can give
    source_files.ex      which files are the project's own
    syntax.ex            the syntax tree of a file, by Elixir's own parser
    node.ex, place.ex    a node of the tree, and a node with the ones around it
    names.ex             the parts of names such as `Shop.Repo.get`
    source_module.ex     a module: its code, functions, attributes and imports
    workspace.ex         every module of a project, and what `use` brings in
    tests.ex             the tests that the suite runs
    assertion.ex         which calls are assertions
    outcomes.ex          the check on which tests can fail
    failures.ex          the check on which failures the tests name
    waits.ex             the check on how tests wait for other processes
    tasks.ex             the check on tasks and processes that the code starts
    origin.ex            fixed, unknown or from outside: what a value can be
    sources.ex           where values from outside come in
    origins.ex           follows values through the code
    sinks.ex             calls that must not be given a value from outside
    evaluations.ex       the check on calls that run text as code
    atom_makers.ex       the check on calls that make atoms
    web.ex               the check on how the web layer reaches the database
    field_list.ex        the names in a written list of fields
    casts.ex             the check on which fields a changeset takes
  fixtures/<language>/<set>/
    expected.json        per-validator expected verdicts and the config the
                         validators receive
    <arm>/               a workspace fixture, e.g. pass/ and fail/
  fixtures/rust/rate-card/           the three exercise sets: one Rust,
  fixtures/python/fx-settlement/     two Python, each a reference solution
  fixtures/python/probe-fanout/      (pass/) and an untouched skeleton (fail/)
```

Each entry point is a few lines. One in Python puts `lib/` on `sys.path` and calls
`runner.main(<intent key>)`. One in Rust is a POSIX `sh` script that names the intent and
reads in `rust/adherence/run.sh`. One in Elixir loads `elixir/lib/start.ex` and
calls `Adherence.Start.run` with the intent key, the module of the check, and the files in
`elixir/lib/` that the check needs besides the ones that all need. An entry point is an
executable file directly in the folder of its language. The slug matches the record file name,
so `checks/rust/put-gateways-at-effect-boundaries.sh` validates
`intents/craftsperson/rust/put-gateways-at-effect-boundaries.toml`. The Phoenix
records are in `intents/craftsperson/elixir/phoenix/`, and their entry points in
`checks/phoenix/`.

A general intent can have a validator for each of several languages. Its key has no
language in it, so `checks/rust/test-observable-behavior.sh` and
`checks/elixir/test-observable-behavior.exs` both validate
`intents/craftsperson/test-observable-behavior.toml`. Where a language record has
the same slug as its general intent, the entry point belongs to the language
record.

## Declaring a validator

An intent of one language names its validators in its own record. A general intent names
none: it says what is asked, and the pack of a language says how that language checks it.
So a new language never needs a change to a general intent.

### Of a general intent, in a pack

`packs/<ecosystem>/pack.toml` lists the general intents that a pack checks:

```toml
[[checks]]
intent = "craftsperson/test-observable-behavior"
type = "static-check"
run = "checks/rust/test-observable-behavior.sh"
description = "Every test asserts an outcome, so it can fail."
required = true
```

The folder has the name of an ecosystem in `ecosystems.toml`, and that is the language of
each entry, so an entry has no `language`. The other fields are those of an evidence entry,
below. `assay validate` reports a general intent that names a language itself.

### Of an intent of one language, in its record

```toml
evidence = [
  { type = "architecture_review", description = "...", required = true },
  { type = "static-check", language = "rust", run = "checks/rust/put-gateways-at-effect-boundaries.sh", description = "A project-owned gateway trait is declared, implemented by a concrete adapter, and depended upon by at least one module that performs no I/O.", required = true },
]
```

`run` is relative to the repository root. `language` is the source language the
validator reads; the verifier runs the entries matching the languages it detects
in each project of the codebase (see below). `description` is what an agent sees,
because it goes into the guidance — so write it as the observable expectation the
check enforces, not as "runs a script". `required` decides whether a failing
verdict fails the verification run.

### Naming the rules of a linter instead

When a standard linter already looks for what an intent asks, name its rules. Do not
write a validator for it:

```toml
{ type = "lint", language = "rust", tool = "clippy", rules = ["panic", "unwrap_used"], description = "Clippy refuses unwrap and panic outside test code.", required = true },
```

`assay` then reads the settings of the project to see whether they switch the rules
on. It does not run the linter. It can read the settings of `clippy` and `credo`. A
record can have both kinds of entry, and a validator then looks only for what no rule
covers. When a rule makes a part of a validator redundant, take that part out in the
same commit.

Name a rule only when it asks what the intent asks. Try it first on the fixtures and on
real code. A rule that also refuses code the intent allows is no substitute for a
validator. Credo's `UnsafeToAtom` refuses every `String.to_atom/1`, also on names that
the project wrote, and misses `&String.to_atom/1`. So `prevent-unbounded-atom-creation`
does not name it.

Clippy sees only the code of the build it is run on. Code behind a feature that is off
there is not looked at.

## Invocation protocol

The verifier runs each validator as a subprocess, from the repository root:

```text
<repository-root>/checks/<language>/<slug> --workspace <project-folder> --config <json-file>
```

`<slug>` stands for the whole file name, as `run` in the record has it.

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
- `to_judge` is optional. It lists places that are not faults and that only a person
  can settle, such as a call that makes an atom of a value whose origin the code does
  not show. Each item has a `text` and one or more `locations`. `evidence` says the same
  in words, because only `evidence` is recorded. A verifier shows these places, and never
  counts them as violations. Leave the key out when there are none, and from any
  verdict that is not `null`.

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

### When what a check looks for is not there

That something is absent is not a fault in itself. A folder of small scripts has no
domain models to freeze, and no async functions that could block. The Python checks
answer:

- `"applicable": false`, when nothing in the project raises the question of the
  intent. Without tests, there is nothing to say about their names or their place.
- `"followed": null`, when something raises it and the check finds no fault. Code
  that raises only built-in exceptions is an example: a check cannot tell whether a
  caller needs one of the project's own.
- `"followed": false`, only when the code that the intent is about is there, and lacks
  what the intent asks of it. Tests that do not have the agreed names are an example.

### When there is no verdict

Anything else is a nonzero exit with the reason as the first line of stderr: the program
behind the check cannot be built or run, the workspace is unreadable, or the config lacks
a key the check needs. The verifier records that intent as *unchecked*. A validator never
prints a verdict it did not compute, and everything diagnostic goes to stderr; stdout
is the verdict alone.

When a check needs a setting that the project has not supplied, the reason is one plain
sentence that says what the check needs and names the setting. A Python check raises
`MissingSetting` with that sentence, and a Rust check returns `Refusal::MissingSetting`.
When a check cannot read the code, because its
toolchain is too old or because no file parses, one plain sentence says that too.

Config keys the current Python and Rust checks read (the Elixir and Phoenix checks
read none): `business_rule_pattern` and
`business_rule_minimum_matches` (which literals mark a project's business rules,
for the functional-core checks and the Python gateway-mocking check, which give
no verdict without the pattern), `package` (the project's package name),
`blocking_symbols` (the calls that block, for the check on async I/O, which gives
no verdict on async code without them), `bounded_operations` (the awaited calls that
need a timeout) and `resource_symbols` (what has to be closed, besides the files,
sockets and HTTP clients that the check knows). One more is a harness affordance:
`baseline_root`, a workspace whose public items the Rust check on documentation leaves
out, so only new work is scored. The benchmark passes the untouched scenario skeleton. It
does nothing when absent.

A Python check reads `business_rule_pattern` as Python's `re` does. A Rust check reads it
with the syntax of the `regex` crate, and look-around and back-references work too. Write
a `[` inside a character class as `\[`, and both read it the same way.

## Two rules that read messages

### A reason why the code cannot fail

`use-results-for-recoverable-library-errors` allows `.expect("..")` and
`unreachable!("..")` outside test code when the message states why the code cannot
fail: "ListRowJson is serializable", "non-empty, checked above". Every other
`expect` and `unreachable!` is a finding. `unwrap`, `panic!`, `todo!` and
`unimplemented!` are for Clippy to refuse, and the record names those rules. A
message states no reason when:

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
It also does not see an `expect` inside the arguments of a macro in production
code.

### A diagnostic message

`use-structured-tracing` asks where diagnostic messages go. Section 6 of the
[`cli-ux` skill](../plugins/design/skills/cli-ux/SKILL.md) tells them apart
from the output of a command and from notices to the person who runs it. In a package that builds a program, and in the workspace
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

## Which crates the Rust checks read

A Rust check reads every crate in the folder it is given and below it: each folder
with a `Cargo.toml` that has a `[package]`. The crate does not have to be a member of
the workspace. The rules are:

- Hidden folders are left out, and so are `node_modules`, `vendor`, `third_party`,
  `deps`, `target`, `_build`, `fixtures` and `testdata`. A crate there is read only
  when the workspace lists it as a member.
- A file belongs to the innermost crate it is in, so nothing is counted twice.
- A crate under the `tests/` or `benches/` of another crate is test code of that
  crate. One under its `examples/` is not read, unless the workspace lists it.
- The checks do not read `.gitignore`. A crate that it leaves out is read too.

`centralize-curated-lint-policy` asks two things. A member inherits the lints of the
workspace. A crate that the workspace does not list cannot inherit them, so it has a
`[lints]` table of its own, or inherits from a workspace of its own.

## How the Rust checks read code

The Rust checks are one program, the crate in `rust/adherence/`. It reads each file with
`syn` and takes the facts from it: item shapes, call sites, macro invocations, and the
test scope each sits in. Each check is a function from those facts to a verdict. The code
that is read is never built or run.

A file that does not parse gives no facts. It is named in
`signals.files_that_cannot_be_parsed` and in the evidence, and the check goes on without
it. Its text still counts for the checks that search the text. Such a project is never
shown to hold an intent, so `followed` is null where it would be true. When no file parses
there is no verdict. `centralize-curated-lint-policy` reads no Rust source, so this does
not touch it.

### What counts as test code

`src/facts/modules.rs` follows the `mod name;` declarations from each crate root the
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

Each file has `in_test_scope`, and `test_spans` gives the lines of the test-gated items in
a production file. Checks that search the text read `production_source`, which leaves
those lines out.

### What is read from test code only

Most of what a test does sits in the arguments of a macro, such as
`assert!(parse("").is_err())`, and `syn` leaves those arguments as tokens. In test
scope `src/facts/` parses them as far as they are ordinary Rust, so the calls in
them are in `calls` like any other. It also gives:

- `tries`: the item around each `?`.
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
  imports, is one of the paths in `src/reach.rs`: an I/O module, a tool such as `tempfile`, the
  clock, a sleep or a source of randomness. A method call does not count, because
  nothing says whether `files.write(..)` is a disk or a fake. A test with
  `#[ignore]` is not in the fast layer. In `signals`, `implementation_does_too`
  says whether the production code of the same file reaches the same thing, as it
  does when a gateway has its own tests.

### Building the program

A validator does not build inside this tree. The verifier can run it from a scratch copy
of a pinned revision, where a `target/` folder is wasted work. `rust/adherence/run.sh`
keeps the program in a cache:

```text
${XDG_CACHE_HOME:-~/.cache}/guidelines-checks/rust-adherence/<digest>/release/rust-adherence
```

- `<digest>` is a SHA-256 over `Cargo.toml`, `Cargo.lock` and every file under `src/`, with
  their paths. The same source gives the same program, wherever the tree was copied. A
  change to the source gives another digest, and one more build.
- When the program is not there, the script runs `cargo build --release --locked` with a
  `--target-dir` of its own, and moves the finished program into place. So several checks
  can start at once on an empty cache. With cargo 1.91 or newer they compile only once
  together. An older one compiles once for each.
- The first build can download the crates in `Cargo.lock`. No later run uses the network.
- A build that works writes nothing. When there is no cargo or the build fails, the first
  line of stderr says so, and what cargo said follows it.
- `--locked` means that a change to `Cargo.toml` has to come with its `Cargo.lock`.

The crate has its own tests. They touch no disk. Run them after a change to it, with a
target folder outside this tree:

```bash
export CARGO_TARGET_DIR="$(mktemp -d)"
cargo fmt --check --manifest-path checks/rust/adherence/Cargo.toml
cargo clippy --locked --all-targets --manifest-path checks/rust/adherence/Cargo.toml -- -D warnings
cargo test --locked --manifest-path checks/rust/adherence/Cargo.toml
RUSTDOCFLAGS="-D warnings" cargo doc --locked --no-deps --manifest-path checks/rust/adherence/Cargo.toml
```

## How the Elixir checks read code

The Elixir and Phoenix checks are Elixir scripts. They read each file with Elixir's own
parser, and work on the syntax tree with three things worked out: full module names,
`x |> f(y)` as `f(x, y)`, and `~w(a b)a` as a list.

- Nothing in the workspace is compiled, evaluated or loaded, and Mix does not start.
- The parser makes an atom of each name in the code. A check stops before the table of
  atoms is full, and gives no verdict.
- The first line of an entry point clears `ERL_FLAGS`, `ERL_AFLAGS`, `ERL_ZFLAGS` and
  `ERL_LIBS`, and sets `ELIXIR_ERL_OPTIONS`. So the options that a person has for their own
  sessions have no effect. `+fnu` makes file names UTF-8 on a machine without a locale.
  Without it, Elixir there prints a warning before the reason on stderr.
- A version manager can choose an Elixir by the current folder. The verifier runs a
  validator from the root of this repository, so the workspace does not choose the one that
  reads it.
- Each run compiles the modules that its check needs, in memory. It writes nothing to disk.
- They are written for Elixir 1.14 or newer, and have been run with 1.14, 1.17, 1.19 and
  1.20. With an older one there is no verdict, and the first line of stderr says so. Without
  an `elixir` command, that line comes from `env`. `calibrate.py` then shows it in each
  Elixir and Phoenix row and fails.
- The text of a syntax error comes from the parser, and so does its line. Another version
  of Elixir can say it in another way.
- A file that does not parse is named in `signals.files_that_cannot_be_parsed` and in
  the evidence, and the check goes on without it. When none parses there is no verdict.
- The modules have no tests of their own. The fixture sets prove them. After a change,
  format them and look for warnings, which a run does not show:

```bash
mix format checks/elixir/*.exs checks/elixir/lib/*.ex checks/phoenix/*.exs
elixirc --warnings-as-errors -o "$(mktemp -d)" checks/elixir/lib/*.ex
```

### Which files the Elixir checks read

Every `.ex` and `.exs` file below the workspace counts, except those in hidden folders,
in `_build`, `deps`, `fixtures`, `node_modules`, `target`, `testdata`, `third_party` and
`vendor`, and in a git repository inside the workspace. `test/support/fixtures` is read,
because Phoenix puts the functions there that set up test data.

Paths are judged from the nearest folder with a `mix.exs`, so an umbrella works too.
Tests are in `test/**/*_test.exs`, and the rest of `test/` is help for them. The running
system is each `.ex` file outside `bench`, `config`, `examples`, `priv`, `rel`,
`scripts` and `test`, without the mix tasks.

What a project's own `use ShopWeb, :controller` or `use Shop.DataCase` brings in is read
from the `quote` blocks of that module. What the `use` of a package brings in is known
only for the packages named in the code. HEEx and EEx templates are not read.

### What each Elixir check sees

Each looks for faults a reader would agree with, and answers `null` when it finds none.
Where the code leaves a doubt, it reports nothing, or lists the place in `signals` and in
the evidence for a reader.

- `test-observable-behavior`: a test that cannot fail on an outcome. These count as
  asserting: `assert` and `refute` with anything that can be false, a function with one
  of these words in its name, `flunk`, `raise`, a match that the result of a call has to
  fit (`{:ok, order} = ..`), a function whose name ends in `!`, a `case` without a clause
  for the rest, a `receive` without `after`, a helper of `Phoenix.ConnTest` or
  `Phoenix.LiveViewTest` that raises, and a mock expectation that is verified. A helper
  of the project counts when it does one of these, and a helper from a package that the
  check does not know always counts. Skipped tests are left out.
  It does not see a test whose only such match or `!` is in what it arranges, an
  assertion in a loop over an empty list, or an assertion about something that does not
  matter.
- `cover-edge-cases-and-failure-paths`: an assertion that accepts any failure. That is
  `{:error, _}`, `refute match?({:ok, _}, ..)`, `assert_raise RuntimeError` without a
  message, a `catch_error` whose result nobody reads, and `refute changeset.valid?` in a
  test that reads no error of the changeset. It is not a fault when the test looks at the
  error elsewhere, or when the error comes from the file system, a socket or a parser
  and not from the project. An `ArgumentError` without a message is listed only.
  It does not see `{:error, %Ecto.Changeset{}}`, which says which kind of error it is
  and not which field, or a failure that no test covers.
- `synchronize-tests-with-process-signals`: `Process.sleep`, `:timer.sleep` or a
  `receive` with only an `after`, in a test or in a helper that it calls, and a loop that
  sleeps between looks at the state of a process. A loop that sleeps between looks at
  something else, such as a port, is listed: there may be no signal to wait for. A sleep
  in a function that the test hands to other code is no fault, because it stands for slow
  work. The check does not apply when no test touches a process.
  It does not see an `assert_receive` with a time limit that is too short, or a wait that
  a package does.
- `prevent-untrusted-code-evaluation` and `prevent-unbounded-atom-creation`: a value
  from outside that reaches a call that runs it as code, or makes an atom of it. From
  outside means the parameters of a Phoenix callback or a controller action, what is read
  from a `conn`, an HTTP response, decoded JSON, a file or standard input. The check
  follows such a value through variables, pipes, matches, maps and the functions of the
  project that it is given to. A value is listed, and is no fault, when the code does not
  show where it comes from, or when a function on its way asks whether it is allowed, as
  in `when column in @columns`.
  Macros and module bodies run when the project is built, and mix tasks, scripts, config
  and migrations are run by a person of the project. Those calls are listed. Tests are
  not read for these two, because a test gives a function only what the repository holds.
  The check does not follow what a function of the project returns, what a process
  keeps in its state or what a database holds. It does not know `EEx.compile_string`, a
  command of the operating system, or `:erlang.binary_to_term`.
- `supervise-and-time-bound-tasks`: `Task.start` and a `spawn` that the same function
  neither links nor monitors, a `Task.async` whose task is dropped, and a wait for a task
  with the limit `:infinity`. `Task.async` with an await in the same function is no fault:
  the two processes are linked, and the wait has a limit of its own. A process linked by
  hand is listed. In tests, the only fault is an assertion in a process whose failure the
  test does not see. ExUnit ends a test that takes too long, so a wait without a limit
  there has one.
  It does not see a limit that is far too long, what happens after a failure, or
  `GenServer.call(.., :infinity)`, which is not a wait for a task.
- `phoenix/keep-ecto-queries-in-contexts`: a module of the web layer that calls a
  repository or builds a query. The web layer is each module that uses a part of Phoenix
  or of Plug, itself or through the project, that is a `Plug`, or whose name starts with
  a `..Web` namespace. `Repo.preload` counts. A `SELECT 1` does not, because it only asks
  whether the database answers. Tests are left out: they put records in the database and
  look at them, which is not access to data for a page.
  It does not see a query in a context that belongs to one page, or a context that does
  not check who asks.
- `phoenix/protect-system-owned-fields-from-cast`: a `cast` that permits a field which
  the system owns, when the parameters of a request visibly reach it with that field in
  them. The fields are in `elixir/lib/casts.ex`: whose the record is (`user_id`,
  `tenant_id`), what the system records (`confirmed_at`, `hashed_password`), and
  `is_admin` and its like when they come along with ordinary fields. `role`, `roles` and
  `permissions` mean different things in different projects, so they are listed only. So
  is a `cast` where no request visibly reaches the field.
  It does not know the other fields that are the system's own in one project, such as a
  `status` or a price.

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
  typing); `pass/` 8 of 8 followed, `fail/` none applicable.
- `fixtures/python/probe-fanout/` — 8 Python validators (concurrency and
  resource lifetime); `pass/` 7 of 8 followed, and `interface-checked-mocks` finds
  only `AsyncMock`s, which it cannot judge. `fail/` none applicable.

The two Python skeletons hold one lookup function and no tests, so they do nothing
wrong and raise no question. The Python validators are refuted in other sets.

Other sets each pin one behaviour of the checks:

- `fixtures/rust/workspace-lints/`: a lint policy shared by a Cargo workspace.
- `fixtures/rust/unlisted-crates/`: crates that the workspace does not list. In
  `pass/` they hold the intents, one of them is inside another, and the copied and
  the hidden code beside them is not read. In `fail/` every fault is in such a crate.
- `fixtures/rust/no-rule-pattern/` and `fixtures/python/no-rule-pattern/`: the
  checks that need `business_rule_pattern` say so when a project states none, and the
  Python check that needs `blocking_symbols` does too.
- `fixtures/rust/test-modules/`: test modules in files of their own. In `pass/`
  every `unwrap` and `expect` is in code that only tests load, and one test writes a real file. In `fail/` the files look like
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
  empty, or are held somewhere else. What Clippy refuses is there too, and is not
  among the findings.
- `fixtures/rust/unparsed/`: in `some/`, a file that does not parse next to one with a
  fault. In `gateway/`, a crate that would hold the intent if every file could be read. In
  `none/`, no file parses, so there is no verdict.
- `fixtures/rust/diagnostic-output/`: in `pass/`, a program that speaks to the
  person who runs it, next to a library that traces. In `fail/`, diagnostic
  messages that are printed or logged. In `interpolated/`, trace events with their
  data in the text. In `quiet/`, no diagnostic messages at all.
- `fixtures/python/mock-interfaces/`: a mock with the interface it stands for, and
  one without.
- `fixtures/elixir/test-outcomes/`: the ways an ExUnit test can fail, in `pass/`. In
  `fail/`, tests that run the code and cannot fail.
- `fixtures/elixir/named-failures/`: the ways an ExUnit test can say which failure it
  expects, in `pass/`. In `fail/`, the ways it can accept any.
- `fixtures/elixir/process-signals/`: in `pass/`, tests that wait for a signal, next to
  a slow stub and a loop that waits for a port. In `fail/`, sleeps and loops, in tests
  and in their helpers. In `no-processes/`, nothing to wait for.
- `fixtures/elixir/outside-values/`: in `quiet/`, calls that run code or make atoms from
  what the project holds, from a value that is looked up first, or from an unknown
  origin. In `fail/`, the ways in from outside.
- `fixtures/elixir/held-tasks/`: in `pass/`, tasks that something holds. In `fail/`,
  tasks that nobody hears of or waits for without end. `no-tasks/` has none, and holds a
  file that raises when it is compiled and settings for an Elixir that does not exist.
- `fixtures/elixir/unparsed/`: in `some/`, a file that does not parse next to one with a
  fault. In `none/`, no file parses, so there is no verdict.
- `fixtures/phoenix/contexts/`: in `pass/`, a web layer that calls contexts, with names
  that only look like a repository. In `fail/`, the ways to a repository, by way of
  aliases, imports and the project's own `use`. `no-database/` has no repository.
- `fixtures/phoenix/cast-fields/`: in `pass/`, the owner is set by the code, dropped from
  the parameters or replaced in them. In `fail/`, a request reaches it. `no-casts/` has
  no changeset.
- `fixtures/python/absent-conditions/`: in `absent/`, small scripts that raise none
  of the questions the Python checks ask. In `open/`, code that raises them and has
  no fault a check can find. In `fail/`, a fault for each check but the one on mocks,
  which `mock-interfaces/` refutes.

A skeleton arm that a conditional validator reads as not applicable is a
legitimate outcome for that arm: the fixture records `{"applicable": false}`. It is
neither the good arm nor the refuted one, so the gate still requires both from
other fixtures.

## Adding a validator

1. Write the check with only the toolchain of the language it judges.
   - Elixir and Phoenix: a module in `elixir/lib/` with `check(workspace, config)`, which
     returns what one of the functions of `Adherence.Verdict` gives.
   - Python: `check_<name>(workspace, config)` in `lib/adherence/checks.py`, which returns
     `result(...)`, `unproven(...)` or `not_applicable(...)`. Map the intent key to it in
     `CHECKS`.
   - Rust: a module in `rust/adherence/src/checks/` with a function `check` that takes the
     workspace and returns a `Verdict`. Map the intent key to it in `judge` in `mod.rs`
     there. Its own tests are beside it.

   Anything that would have to change per project belongs in `config`, not in the check.
2. Add the entry point `<language>/<slug>.exs`, `<slug>.py` or `<slug>.sh` from an existing
   one, `chmod +x`.
3. Add the `static-check` evidence entry to the intent record, or the `[[checks]]` entry to
   the pack of the language when the intent is general.
4. Add or extend a fixture set so the validator has a good arm and a refuted one,
   and record both in `expected.json`.
5. `python3 checks/calibrate.py` until green.
