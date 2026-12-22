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

Each language with a pack has everything of its own in one folder:

```
packs/<ecosystem>/
  pack.toml              the general intents that the pack checks
  intents/               the intents of the language, with the same paths as their keys
  checks/<slug>.<ext>    one executable entry point per validator, and beside them the
                         code behind them
  fixtures/<set>/
    expected.json        per-validator expected verdicts and the config the
                         validators receive
    <arm>/               a workspace fixture, e.g. pass/ and fail/
  README.md              how the checks of the language read code
```

The [Rust pack](../packs/rust/README.md) and the [Elixir pack](../packs/elixir/README.md),
which has Phoenix too, are complete. The Python checks are not in a pack yet, and are
here:

```
checks/
  README.md              this file
  calibrate.py           the calibration gate for all of them (see below)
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
  python/<slug>.py       one executable entry point per Python validator
  fixtures/python/<set>/ as in a pack
```

An entry point is an executable file directly in the `checks/` folder of its pack, and a
few lines long. It names the intent and starts the code behind it. The slug matches the
record file name, so `packs/rust/checks/put-gateways-at-effect-boundaries.sh` validates
`craftsperson/rust/put-gateways-at-effect-boundaries`. The Elixir pack has those of
Phoenix records too.

A general intent can have a validator for each of several languages. Its key has no
language in it, so `packs/rust/checks/test-observable-behavior.sh` and
`packs/elixir/checks/test-observable-behavior.exs` both validate
`craftsperson/test-observable-behavior`. Where a language record has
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
run = "packs/rust/checks/test-observable-behavior.sh"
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
  { type = "static-check", language = "rust", run = "packs/rust/checks/put-gateways-at-effect-boundaries.sh", description = "A project-owned gateway trait is declared, implemented by a concrete adapter, and depended upon by at least one module that performs no I/O.", required = true },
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
<repository-root>/packs/<ecosystem>/checks/<slug> --workspace <project-folder> --config <json-file>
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

## Calibration

A validator that cannot fail measures nothing. Every validator ships with at
least one good workspace fixture (`followed` is `true` or `null`) and one that it
refutes (`followed` is `false`), in the language it validates, in the
`fixtures/<set>/` of the pack. The set's `expected.json` names, per validator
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

Three fixture sets, `packs/rust/fixtures/rate-card/` and the two below, are the reference solution (`pass/`) and the
untouched skeleton (`fail/`) of a context-mixer benchmark exercise, one set per
exercise:

- `fixtures/python/fx-settlement/` — 8 Python validators (structure, naming,
  typing); `pass/` 8 of 8 followed, `fail/` none applicable.
- `fixtures/python/probe-fanout/` — 8 Python validators (concurrency and
  resource lifetime); `pass/` 7 of 8 followed, and `interface-checked-mocks` finds
  only `AsyncMock`s, which it cannot judge. `fail/` none applicable.

The two Python skeletons hold one lookup function and no tests, so they do nothing
wrong and raise no question. The Python validators are refuted in other sets.

Other sets each pin one behaviour of the checks. The README of a pack lists its own. Those
of Python are:

- `fixtures/python/no-rule-pattern/`: the checks that need `business_rule_pattern` or
  `blocking_symbols` say so when a project states none.
- `fixtures/python/mock-interfaces/`: a mock with the interface it stands for, and
  one without.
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
   - Elixir and Phoenix: a module in `packs/elixir/checks/lib/` with `check(workspace, config)`, which
     returns what one of the functions of `Adherence.Verdict` gives.
   - Python: `check_<name>(workspace, config)` in `lib/adherence/checks.py`, which returns
     `result(...)`, `unproven(...)` or `not_applicable(...)`. Map the intent key to it in
     `CHECKS`.
   - Rust: a module in `packs/rust/checks/adherence/src/checks/` with a function `check` that takes the
     workspace and returns a `Verdict`. Map the intent key to it in `judge` in `mod.rs`
     there. Its own tests are beside it.

   Anything that would have to change per project belongs in `config`, not in the check.
2. Add the entry point `<slug>.exs`, `<slug>.py` or `<slug>.sh` from an existing one, in the
   same folder as that one, `chmod +x`.
3. Add the `static-check` evidence entry to the intent record, or the `[[checks]]` entry to
   the pack of the language when the intent is general.
4. Add or extend a fixture set so the validator has a good arm and a refuted one,
   and record both in `expected.json`.
5. `python3 checks/calibrate.py` until green.
