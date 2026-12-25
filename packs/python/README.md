# The Python pack

What the catalogue has for Python and uv: the intents of the language and the tool, the
validators that decide from files whether a project holds them, and the fixtures that
prove the validators. It needs Python 3.11 or newer, no package, and nothing of another
language.

[checks/README.md](../../checks/README.md) has the protocol that every validator follows,
and says how to add one and how to calibrate.

## Layout

```
packs/python/
  pack.toml              the general intents that this pack checks
  pyproject.toml         the settings of Ruff and pytest for the checks themselves
  intents/               the intents that are Python's and uv's own
  checks/<slug>.py       one executable entry point per validator
  checks/lib/adherence/  one plain package behind them, standard library only
    runner.py            parse the protocol arguments, run one check, print one verdict
    checks.py            the map from the name of an entry point to its check, and the
                         checks on type syntax, frozen models, the functional core and
                         gateways
    workspace.py         a project, parted into production and test modules
    predicates.py        what several checks ask about code, and the shapes of a verdict
    names.py             the full name of what is called, and where a name gets its value
    closures.py          functions that are made in a loop
    code_shapes.py       types of public functions, containers of data, comprehensions
    concurrency.py       what blocks asyncio, its tasks, cancellation and time limits
    task_waits.py        which tasks a function waits for one at a time
    failures.py          which exceptions the code raises, catches and hides
    prechecks.py         `if path.exists()` before a use of the path
    resources.py         files, sockets and clients that have to be closed
    trust.py             data from outside, protections against it, and stored data
    test_shapes.py       tests that can fail, fixtures that are copied, tasks of tests
    test_style.py        where tests are, and how they are written
    doubles.py           what an `AsyncMock` without an interface stands for
    disk.py, memory_disk.py
                         the files of a project, and a stand-in for the specs
    repository.py        the repository around a project, and its files with gates
    ignored_files.py     which files git leaves alone
    yaml_text.py, shell.py
                         the parts of YAML and of the shell that gates use
    workflows.py         the jobs and steps of a workflow of GitHub
    programs.py          what a command starts, behind `uv run`, `uvx` and the like
    gates.py             the model of the gates: every command that they come to
    gate_verdict.py      the answers that the checks of gates share
    gate_checks.py       the checks on lint, format, tests, coverage, audit, docs, builds
    manifest.py          what pyproject.toml and uv.lock say
    file_checks.py       the checks on the lock file, versions, dependencies and layout
    documents.py         the commands in Markdown files
    uv_commands.py       the checks on how gates and documents use uv
    suppressions.py      the `noqa` comments
    *_spec.py            the specs of the modules, beside them
  fixtures/<set>/        what the validators are proven on
```

An entry point puts `checks/lib/` on `sys.path` and calls `runner.main` with its own
name. It writes no bytecode, because the verifier can run it from a copy of a pinned
revision. A record of Python and one of uv that ask the same name the same entry point.

After a change, in this folder:

```bash
uvx --with pytest pytest
uvx --python 3.11 --with pytest pytest
uvx ruff check .
uvx ruff format --check .
```

The specs read no file and start no process. The fixtures show that the entry points,
the disk and the verdicts work together.

## What the answers mean

- **Refuted** (`followed: false`): the files show something that breaks the words of the
  intent. The check names each place.
- **`null`**: the check found no fault. The files seldom show all that an intent asks. Only the checks on
  frozen models, mocks, `TestCase`, the functional core and gateways can answer `true`. The evidence says what was not looked at.
- **`null` with a question** in `to_judge`: the check found a place where it cannot tell
  sound code from a fault. A person has to look.
- **Not applicable**: nothing in the project raises the question of the check.

## How the checks read code

- They parse each file with `ast`. Nothing of the workspace is imported or run.
- Imports are followed, so `from time import sleep` and `import time as t` are the same.
  Types are not worked out: `path.open()` is known by its arguments and by the name in
  front of it.
- A module is a test when its name is `test_*.py`, `*_test.py` or `*_spec.py`, or when it
  is in `test/` or `tests/`. The rest is production code.
- `fixtures/`, virtual environments and the folders of tools are not read. A folder with
  its own `.git` is not part of the project.
- A file that does not parse is named in the evidence, and the check goes on without it.

## How the checks read gates

A gate is what stops work that is not good enough. The checks take it from two places, in
the project and above it, up to the folder with `.git`:

- `.hone-gates.json`. A gate with `"required": false` stops nothing.
- the workflows of GitHub. One that starts only by hand or on a schedule stops nothing.

From there they follow `uv run`, `uvx`, `python -m`, `sh -c`, `cd` and
`working-directory`. A command counts for a project when it runs in its folder, in one
below it or in one above it.

| What a gate has | What it counts for |
|-----------------|--------------------|
| A comment, an `echo`, a step with `if: false` | Nothing |
| `\|\| true`, `continue-on-error`, `--exit-zero`, a pipe that hides the failure | It runs and stops nothing, so it does not count. The evidence says why |
| `if:` with a condition, a workflow that another one calls | It counts, and the evidence says what is not certain |
| `make`, `tox`, `nox`, `just`, `pre-commit`, a shell script, an action or workflow from elsewhere, a Python file that starts other programs | It cannot be followed |
| Git hooks, and the files of other services such as `.gitlab-ci.yml` | They cannot be followed |

When the gates lack what an intent asks, the answer is refuted if all of them could be
followed. If something could not, it is `null`, with a question that names it. A project
without gates is refuted too.

`yaml_text.py` and `shell.py` read only the parts of YAML and the shell that they are
sure of. They give up on the rest, and then the file or command cannot be followed.

## Rules of Ruff, and checks beside them

Where a rule of Ruff asks what an intent asks, the record names the rule, and the check
beside it looks only for what the rule does not see. `assay` reads whether the settings
switch the rule on. It does not run Ruff.

| Rules | What our own check adds |
|-------|-------------------------|
| `B006` | `bytearray()` as a default, and a list, dict or set behind a type such as `Sequence` |
| `C901`, `B024`, `C4..` and `SIM1..` for idioms, `B017`, `FURB129` | Nothing. The rest of these intents is for a person |
| `UP006`, `UP007`, `UP035`, `UP045` | `from __future__ import annotations`, `Optional` and `Union` with a quoted name in them, and every old alias in a project for Python 3.9 or older |
| `E722`, `S110`, `S112` | `except BaseException`, `except Exception: ...`, and `except:` that raises again |
| `SIM105` | `except X: pass` after a `try` of several statements, and `suppress(Exception)` |
| `RUF006` | A task that is given a name, and that nothing waits for. Two or more that a function waits for one at a time |
| `ASYNC210`, `ASYNC221`, `ASYNC222`, `ASYNC230`, `ASYNC250`, `ASYNC251` | A blocking call through a function of the same module, `path.read_text()`, sockets, copies of files |
| `SIM115` | `path.open()`, sockets and HTTP clients, and `open()` in a `return` or in `__enter__` |
| `ANN401` | A public function without types, and `Any` inside another type |
| `PGH004` | A `noqa` without a reason |
| `UP036` | `requires-python`, workflows, backports |
| `S307`, `S501` | `exec`, unsafe YAML, `ssl`, CORS, and questions on shells, SQL and `pickle` |

### Rules that look right and are not

These were tried on small samples or on 25 real projects. Do not name them.

| Rule | Why not |
|------|---------|
| `B023` | It does not see that a function is called in the same round of the loop. All 3 findings were sound code |
| `BLE001` | It also refuses the outer edge of a process, which has to catch everything. 175 findings, most of them there |
| `B904` | It refuses `raise SystemExit` and `raise typer.Exit` in an `except` |
| `S608` | It refuses SQL that is put together from fixed names. Of 14 that were read, 13 were sound |
| `S506` | It does not know a loader that extends `SafeLoader`. Both findings were sound |
| `S301` | It also refuses `pickle` of data that only the program itself writes |
| `S113` | It is about `requests`, which stops an async function anyway |
| `PT011` | A test can expect a `ValueError` without its text when only one thing can raise it |
| `PERF401` | It is about speed, and also refuses loops that read better |
| `TRY002` | It refuses a fake in a test that raises `Exception` on purpose |
| `ANN001`, `ANN201` and the like | A project whose strict type checker asks the same would be called wrong |
| `ASYNC109`, `ASYNC110` | They ask for something else than a time limit |
| `ASYNC220`, `ASYNC240` | To start a process does not wait for it. The second also refuses `exists()` |
| `RUF100` | What it finds depends on which other rules are on |

## The checks on code

| Check | What refutes it |
|-------|-----------------|
| `captured-closure-loop-values` | A function that is made in a loop is kept, and reads a value that the loop changes. A function that is handed on is a question |
| `catch-only-intended-exceptions` | See the rules of Ruff. `except Exception` that goes on is a question |
| `clean-up-test-tasks` | A test starts a task, and nothing waits for it |
| `deterministic-resource-cleanup` | Something is opened with no `with` or `finally` that closes it. When it is returned or kept in an object, that is a question |
| `eafp-failure-handling` | `if path.exists()` and then a use of that path. A message of its own is a question |
| `enforce-security-at-trust-boundaries` | See the rules of Ruff |
| `graceful-async-timeouts-and-cancellation` | A time limit is `None`, a connection is opened without one, or a handler ends a cancellation |
| `handle-task-cancellation` | A handler in an async function ends a cancellation that the function did not ask for |
| `immutable-domain-models` | A Pydantic model, dataclass or `NamedTuple` that is not frozen |
| `native-modern-type-syntax`, `no-shared-mutable-defaults`, `nonblocking-async-io`, `suppress-only-expected-exceptions` | See the rules of Ruff |
| `protect-persistent-data-integrity` | A schema for SQLite has references, and nothing sets `PRAGMA foreign_keys`. Other stores are not looked at |
| `scalable-collection-processing` | A comprehension with three levels of `for`, or more |
| `specific-domain-errors` | `raise Exception(...)`, and see the rules of Ruff |
| `structured-concurrent-lifetimes` | See the rules of Ruff. Tasks that `gather` or `wait` gets are sound. A single task, or one that is kept on an object or returned, is a question |
| `typed-public-contracts` | A public function without the type of a parameter or of its result |
| `validate-untrusted-input-at-boundaries` | Decoded data gets a type from `cast` or an annotation, or fills a dataclass or `model_construct` |
| `validated-pydantic-data-models` | A dataclass or class of attrs that only holds data, or version 1 of Pydantic. One with methods is a question |
| `functional-core-imperative-shell`, `gateway-only-mocking` | They need the setting `business_rule_pattern`, and give no verdict without it |

## The checks on tests

| Check | What refutes it |
|-------|-----------------|
| `colocated-module-specifications` | A test in a folder of tests, not named `*_spec.py`, or pytest that does not look for that name |
| `interface-checked-mocks` | `Mock()` without `spec`, and `AsyncMock()` without one when the test uses it as an object, such as `client.fetch.return_value = ...`. One that stands for a single function is sound. One that shows neither is a question |
| `isolated-async-tests` | Async tests without a plugin and a mode or marker |
| `native-pytest-assertions` | `TestCase` and `self.assertEqual` |
| `parametrized-behavior-cases` | Five tests of a class or module that differ only in their literal values |
| `readable-bdd-specifications` | A test that is not `should_...` in a `Describe...` class |
| `reusable-pytest-fixtures` | The same fixture under the same name in two modules, with the same imports behind it |
| `test-observable-behavior` | A test that asserts nothing. When the code that it calls can raise, that is a question |
| `unit-integration-test-separation` | A module called an integration test, without a marker of its own |

## The checks on files and gates

| Check | What refutes it |
|-------|-----------------|
| `build-standard-python-distributions` | Gates build with another tool than `uv build`, or only one of the two distributions |
| `centralize-project-management-in-uv` | A gate or a Markdown file uses pip, Poetry, pyenv or the like for the project |
| `classify-dependencies-by-role`, `isolated-development-dependencies` | A common tool for development is in `project.dependencies` |
| `commit-cross-platform-lockfile` | No `uv.lock`, one that git ignores, or one made for other dependencies |
| `conventional-src-project-layout` | The package is not in `src/`, or there is no README |
| `coverage-gated-tests` | No gate stops below a threshold of coverage |
| `dependency-vulnerability-audits` | No gate audits the dependencies. `uvx pip-audit` alone audits itself |
| `deployment-aware-version-constraints` | A program without exact versions, or a published library that asks for one version or for none |
| `enforce-zero-ruff-warnings`, `require-consistent-formatting`, `zero-warning-lint-and-format` | No gate stops for a finding of `ruff check` or `ruff format --check` |
| `execute-project-tools-through-uv` | A tool of the project is started without `uv run` or `uvx` |
| `gate-lint-suppressions` | A `noqa` without a reason |
| `initialize-projects-with-uv` | A file that `uv init` makes is not there |
| `isolate-ephemeral-tools-with-uvx` | A gate installs a tool before it runs it |
| `pin-python-runtime` | No `.python-version`, or one that `requires-python` leaves out |
| `preserve-python-311-baseline` | Python before 3.11 in `requires-python` or a workflow, or code that is only for it |
| `reliable-uv-dependency-management`, `sync-environment-to-lockfile` | Another lock file, or `pip install` in a gate |
| `require-passing-tests` | No gate runs pytest and stops when a test fails |
| `synchronized-buildable-documentation` | There are pages for MkDocs, and no gate runs `mkdocs build` |

## Settings

A codebase states these in its `assay.toml`. Only the first is ever needed.

| Setting | What it is for |
|---------|----------------|
| `business_rule_pattern` | Which values are business rules, for the functional core and the mocks of gateways |
| `blocking_symbols` | More calls that block, such as those of a database driver, for `nonblocking-async-io` |
| `bounded_operations` | More calls that need a time limit, for `graceful-async-timeouts-and-cancellation` |
| `resource_symbols` | More calls that open something, for `deterministic-resource-cleanup` |

## Intents without a check

- `dependency-freshness-review`, `uv/track-dependency-staleness`: whether a version is old
  is not in the files, and a review leaves no trace there.
- `fit-for-purpose-record-shapes`, `uv/choose-record-shapes-by-access`,
  `precise-generic-abstractions`: what is right depends on how the data is used.
- `uv/use-async-for-io`: code without async can be right, and the files do not say when.

## Fixtures

Two sets are the reference solution (`pass/`) and the untouched skeleton (`fail/`) of a
context-mixer benchmark exercise. The two skeletons hold one lookup function and no
tests, so they do nothing wrong and raise no question.

- `fx-settlement/`: structure, naming and typing.
- `probe-fanout/`: concurrency and the lifetime of resources.

The other sets refute the checks, or pin one behavior of them:

- `uv-project/`: a whole project with its gates. `kept/` keeps to the intents, `broken/`
  has a fault for almost every check, `careless/` has the quieter faults, `unread/` has
  gates that cannot be followed, and `bare/` is a single script.
- `no-rule-pattern/`: the checks that need `business_rule_pattern` say so when a project
  states none.
- `mock-interfaces/`: a mock with the interface it stands for, and one without.
- `absent-conditions/`: in `absent/`, small scripts that raise none of the questions the
  checks ask. In `open/`, code that raises them and has no fault a check can find. In
  `fail/`, a fault for each check of code.

A lock file that git ignores is proven in `ignored_files_spec.py` and
`file_checks_spec.py`, because git would leave such a fixture out.
