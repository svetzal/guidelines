# The Rust pack

What the catalogue has for Rust: the intents of the language, the validators that decide
from source whether a crate holds them, and the fixtures that prove the validators. It
needs `cargo`, with Rust 1.85 or newer, and nothing of another language.

[checks/README.md](../../checks/README.md) has the protocol that every validator follows,
and says how to add one and how to calibrate.

## Layout

```
packs/rust/
  pack.toml              the general intents that this pack checks
  intents/               the intents that are Rust's own
  checks/<slug>.sh       one executable entry point per validator
  checks/adherence/      the program behind them, a standalone crate
    run.sh               finds the program or builds it, and runs one check
    src/main.rs          reads the arguments, prints a verdict or a reason
    src/protocol.rs      one run: the arguments, the settings, the check, the document
    src/tree.rs          reads folders and files; the only code that touches the disk
    src/repository.rs    where the project is in its repository, and the files above it
    src/crates.rs        which folders are crates, and which files are read
    src/manifest.rs      what the `Cargo.toml` files say
    src/facts/           what a source file holds, read with `syn`
    src/workspace.rs, src/module.rs      the crates of a project, and one file
    src/functions.rs, src/assertions.rs  what test code does, and which tests can fail
    src/imports.rs, src/reach.rs         full paths of names, and what they reach
                                         outside the process
    src/scopes.rs        the modules of a crate, and what a path stands for in each
    src/libraries.rs     the libraries, and which of them can be there for a program alone
    src/public_api.rs    which functions of a library a caller can reach
    src/helpers.rs       which helper in the test code a call goes to
    src/build_suite.rs   the tests in `tests/` that run by default, and what they reach
    src/reasons.rs, src/prints.rs        what messages say: stated reasons, diagnostic
                                         prints, and named fields
    src/gates/           what the gates of a project run: workflows, gate lists and tasks
    src/checks/          the checks, one file for each intent
  fixtures/<set>/        what the validators are proven on
```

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

The Rust checks are one program, the crate in `checks/adherence/`. It reads each file with
`syn` and takes the facts from it: item shapes, call sites, macro invocations, and the
test scope each sits in. Each check is a function from those facts to a verdict. The code
that is read is never built or run.

A file that does not parse gives no facts. It is named in
`signals.files_that_cannot_be_parsed` and in the evidence, and the check goes on without
it. Its text still counts for the checks that search the text. Such a project is never
shown to hold an intent, so `followed` is null where it would be true. When no file parses
there is no verdict. `centralize-curated-lint-policy` and the checks on files and gates
do not judge Rust source, so this does not touch them.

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
- `locals`: the names that a function gives to values, its parameters too, and where
  each value comes from, as far as its expression or its type says. A method call has
  the same for its receiver.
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
  there, such as the one from `try_recv`. For a parser, that it refuses a text is often
  the whole outcome. So an error that comes straight from a call to `parse`, `parse_*` or
  `from_str` is a question in `to_judge`, and not a fault: can the parser refuse that text
  for more than one reason? Then the test should say which. These are in
  `signals.parsers_that_only_refuse`. No other name counts, so an assertion about
  `try_from`, `validate` or a guard stays a fault. So does `#[should_panic]` without an
  expected text, also around a parser.
- `use-purpose-specific-test-layers`: a call from a test under `src` that reaches
  outside its own process. The call counts when its full path, read through the
  imports, is one of the paths in `src/reach.rs`: an I/O module, a tool such as `tempfile`, the
  clock, a sleep or a source of randomness. A method call does not count, because
  nothing says whether `files.write(..)` is a disk or a fake. A test with
  `#[ignore]` is not in the fast layer. In `signals`, `implementation_does_too`
  says whether the production code of the same file reaches the same thing, as it
  does when a gateway has its own tests. It also looks for tests in `tests/` that reach
  outside, and for public functions without a doctest, as the next two parts say.

### Tests in `tests/` that reach outside the process

No test that `cargo test` runs by default does I/O, in `src` or in `tests/`. A test that
needs a real tool, process or file system is in `tests/*.rs`, and an
`#[ignore = "integration: .."]` leaves it out of a normal run.
`use-purpose-specific-test-layers` lists the tests in `tests/` that reach outside and have
no `#[ignore]`, in `signals.build_suite_tests_that_reach_outside`. One of them refutes the
intent.

**Which tests count.** Cargo builds a test target from each `tests/*.rs`, from each
`tests/*/main.rs`, and from the `path` of a `[[test]]`. The check reads those files and what
they declare with `mod`. A test in a file that two targets load is there once.

**What reaching outside is.** It is the same as for a test under `src`: the same paths, and
the same exceptions. A clock that `start_paused` stops costs nothing, and neither does a
`Command` that is read and never started. The paused clock of a test counts for its helpers
too.

**How a test is followed.** Its calls lead to helpers in the test code of the package, and
those to others. A free function is looked up through modules and imports, as the compiler
does it. A method is followed when the test code defines the type of the receiver and the
source says that the receiver has it: `World::new()`, `Self::new()`, a literal, a parameter
with a type, or what a helper says it returns. For each thing that a test reaches, the
signal has the nearest call, its place, and in `through` the helpers on the way there.

**What the check does not see.** None of these is called a fault:

- What the code under test does. A test that only calls the library, which then reads a
  file, is not listed. Neither is one that uses a helper from another package.
- A method of a value whose type the source does not settle: a field, an element of a list,
  what is in a `Result` or an `Option`, or a `dyn` or `impl` type. The same goes for a
  method that comes through `Deref` or that a trait gives by default.
- A function that is handed over as a value, as in `spawn(serve)`, and a type that a
  function defines in its own body.
- What a macro of the test code does, and tests that a macro makes.
- A method that reaches the disk by itself, such as `path.exists()`, and a tool that another
  file of the tests exports again with `pub use`.

### Public functions without a doctest

`use-purpose-specific-test-layers` lists each public function and method of a library, and
whether its documentation has a doctest. A missing doctest refutes the intent.

**Which functions count.** A library starts in `src/lib.rs`, or in the `path` of `[lib]`.
What only a program loads is not in it. A plain `pub fn` counts when a caller outside the
crate can reach it:

- A free function is in a chain of `pub mod` from the crate root, or a `pub use` that can
  be reached itself exports it. That can be by name, under another name, with `*`, in a
  group, through a module that is exported, or through several private modules.
- The type of a method can be reached in the same way. The `impl` can be in any module of
  the library.
- Functions of a trait or of an `impl` of a trait do not count. Neither does test code, nor
  what is `#[doc(hidden)]`: the function, its `impl`, its type, a module around it, or the
  `pub use` that exports it.

**What a doctest is.** It is a fenced block in the documentation of the function itself,
with no tag, or with only these: `rust`, `no_run`, `should_panic`, `edition2021` and the
like, `standalone_crate`, `test_harness`, and `ignore-` with a target. A block with
`ignore`, `text`, `compile_fail` or another language is none.

**What a person decides.** A package can have a library and a program. When no other
package in the project depends on it, its library may be there only for its own program,
and then its functions need no doctest. Those without one are in
`signals.public_functions_without_a_doctest_beside_a_program` and in `to_judge`, and are
never faults.

**What the check does not see.** None of these is called a fault:

- Documentation that is not written in place, such as `#[doc = include_str!(..)]`, or that
  is in a `cfg_attr`. Such a function is in
  `signals.public_functions_with_documentation_from_elsewhere`, unless the rest of its
  documentation has a doctest.
- Functions, modules and exports that a macro makes, and functions in an `extern` block.
- Methods of a union or of a `dyn` type, and methods of a type that a caller can reach only
  through a type alias, or only as a value that a function returns.
- An `impl` inside the body of a function or a constant.
- What a library exports from another crate. That crate has to show how to use it.
- A library that starts outside the `src` folder of its crate, and paths in a `use` that
  only the 2015 edition reads from the crate root.
- Code for one platform or one feature is counted with the rest, because no build is
  chosen.

The check is stricter than rustdoc in three places. Rustdoc also compiles a block that is
only indented, a block that starts on the line of a list or quote mark, and a block with an
unknown tag next to `rust`. The check does not count them, so write a plain fenced block.

### Building the program

A validator does not build inside this tree. The verifier can run it from a scratch copy
of a pinned revision, where a `target/` folder is wasted work. `checks/adherence/run.sh`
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
cargo fmt --check --manifest-path packs/rust/checks/adherence/Cargo.toml
cargo clippy --locked --all-targets --manifest-path packs/rust/checks/adherence/Cargo.toml -- -D warnings
cargo test --locked --manifest-path packs/rust/checks/adherence/Cargo.toml
RUSTDOCFLAGS="-D warnings" cargo doc --locked --no-deps --manifest-path packs/rust/checks/adherence/Cargo.toml
```

## The checks on files and gates

These checks find their faults in files, and not in Rust syntax. They read the `Cargo.toml`
files, the `Cargo.lock`, the settings of rustfmt and of the toolchain, and what the gates run.
Those on Miri and on sanitizers also read where unsafe code is. All of them are about files as
they are now. None knows what a change did.

| Check | What refutes the intent |
| --- | --- |
| `audit-dependencies-and-policy` | No gate runs `cargo deny check` with its parts on advisories, bans, licenses and sources, or its `deny.toml` does not have `unmaintained = "all"` and `unsound = "all"`, or ignores an advisory without a reason. A timetable counts as a gate. |
| `avoid-new-async-std-usage` | A package here depends on `async-std`. The check cannot tell since when, and its evidence says so. |
| `cache-rust-ci-artifacts` | A workflow compiles the code for a change, and no job has a cache. |
| `compile-public-documentation` | The project has a library, and no gate runs `cargo doc`, or none that does has the warnings of rustdoc denied. |
| `centralize-workspace-dependencies` | Two crates of the workspace use a dependency, and one of them states its version. |
| `detect-memory-and-race-faults-with-sanitizers` | A package builds native code, calls it and has tests, and no gate runs them with a sanitizer. |
| `detect-undefined-behavior-with-miri` | A package has unsafe code and tests, and no gate runs `cargo miri test`. |
| `enforce-zero-curated-warnings` | No gate runs Clippy, or no run of it has warnings denied, or sees the tests, or sees a feature that is off by default. |
| `fuzz-adversarial-input-surfaces` | The project has fuzz targets, and no gate runs them. To build them is not enough. |
| `preserve-async-runtime` | One package always depends on two async runtimes, and no comment or Markdown file writes about it. |
| `preserve-edition-and-resolver` | Every package has edition 2024, and the workspace resolves with an older resolver than 3. |
| `preserve-feature-semantics` | A published library has a feature that is off by default, and no gate builds it. |
| `preserve-msrv` | No gate compiles with the declared `rust-version`, or `rust-toolchain.toml` puts another in its place. |
| `preserve-public-api-semantics` | A gate publishes a library, and no gate compares its public API with the last release. |
| `prevent-formatting-edition-churn` | No gate runs `cargo fmt --check`, or `style_edition` is not the edition of any package. |
| `run-complete-default-quality-gate` | A command of the default gate is in no gate, and no Markdown file or gate file writes about it. |
| `run-doctests-alongside-nextest` | The gates run `cargo nextest` for a library, and no command runs its doctests. |
| `use-lockfiles-and-semver-ranges-by-artifact` | A program has no `Cargo.lock` or git ignores it, or a published library asks for one exact version of a package that is not its own. |

Only `centralize-workspace-dependencies`, `avoid-new-async-std-usage` and
`compile-public-documentation` can answer `true`. The files say all that the first two intents
ask, and the third asks for a gate that stops on a warning. The others answer `null` when they
find no fault: a file says that a gate runs a command, and not that the command passes.

A person judges the rest, in `to_judge`:

- Miri cannot run native code, and knows few instructions of one processor. So unsafe code in a
  package that calls native code, or in a file that uses `std::arch`, is a question. Unsafe
  code without tests is one too. To set a variable of the environment does not count as unsafe
  code here.
- Unsafe code without native code of its own can need a sanitizer or not.
- A project without fuzz targets gets no fault, because a check cannot tell whether its input
  can be hostile.
- A library beside a program, which no other package here uses, can be there for the program
  alone. Its features and its public API are questions. So is the public API of a library that
  no gate publishes, and of one with a version `0.0.x`.
- A feature whose name starts with `_`, or has `nightly`, `unstable`, `bench`, `test`, `docs`,
  `dev` or `internal` in it, is not for callers and is not looked at.
- Different runtimes in different packages are a question. A runtime that a feature switches
  on, or that is for tests or for one platform, is no second one. Neither is `tokio` without its
  runtime, as a set of channels.
- When no gate runs Miri, a sanitizer or a comparison of the API, and the project writes about
  it, a person reads whether that is a good reason. For fuzz targets only the name of a service
  that runs them counts.

### How the gates are read

`src/gates/` is one model of what the gates run, and every check asks it. It reads:

- `.github/workflows/*.yml` and `*.yaml` at the top of the repository: each step, each
  combination of a matrix, and reusable workflows and actions that are in the same repository
- the commands in `.hone-gates.json`, in the folder of the project and in each one above it
- what those start: aliases of cargo, plain recipes of a Makefile or a justfile, scripts of a
  `package.json`, and a program of the workspace that `cargo run` starts, as far as its source
  shows which commands it can start
- actions that are known to run a command, such as the one for `cargo deny`

A command in a comment, after `echo`, in a step with `if: false`, or in a workflow that only a
person starts is not a gate. A command whose failure stops nothing, such as one with
`|| true` or `continue-on-error`, does not count either, and the evidence says why. A command
under another condition is a question in `to_judge`.

**The gates of a project can be above it.** An app in a part of a repository often has its gates
at the top. So a check looks in each folder above `--workspace`, up to the one with a `.git`. It
stays in the folder that it is given when there is no `.git`, and when that folder is below one
such as `fixtures`. A location never names a file outside the folder of the project: the
evidence and `signals.gates` do.

Each command has a folder: that of its step or its `cd`, or the one in `--manifest-path` or
`-C`. A command in the folder of another app is not about this project, and does not count. It is
in `signals.gates`. A command in the project counts, and so does one in a folder around it where
Cargo finds a `Cargo.toml`. Without one, or when nobody can tell the folder, it is a question.

When there is a `.git` and no gates at all, the gates are missing, and that is a fault. Without
a `.git` the gates can be somewhere else, so the answer is `null`.

**What cannot be followed is never a fault.** A script file, a reusable workflow of another
repository, an action that nobody here knows, a task file that decides something while it
runs, YAML with anchors or tags, a git hook, `pre-commit`, `lefthook` or another CI system can
each run any command. When a command is not found and one of these is there, the answer is
`null`, and `to_judge` says which. A script or an image in the folder of another app is not one
of them.

### How the settings of cargo deny are read

`audit-dependencies-and-policy` reads the settings of each gate that runs `cargo deny check`
on advisories. `cargo audit` is not asked for, and changes nothing. It reads the same
advisories, and only warns of an unmaintained or an unsound crate.

**Which file it is.** The check looks where `cargo deny` 0.22 does. With `--config` it is that
file, from the folder that the command is started in. Without it, the search starts in the
folder of the `Cargo.toml`, which `--manifest-path` can name, and goes up to the top of the
repository. In each folder it tries `deny.toml`, `.deny.toml`, `.cargo/deny.toml` and
`.config/deny.toml`, in that order. For `cargo-deny-action`, the inputs `command`, `arguments`,
`command-arguments` and `manifest-path` are read.

**Unmaintained and unsound crates.** `[advisories]` needs `unmaintained = "all"` and
`unsound = "all"`. Without them, `cargo deny` 0.22 looks for each kind only among the crates
that the workspace itself depends on. Any other value is a fault,
and so is no file at all, because the default settings hold then.

**Reasons.** Each entry of `ignore` needs a `reason` in its table, or a comment behind it on the
same line or on the line directly above. A comment above several entries is about the first one
only. An empty comment and an entry that is commented out give no reason.

**What a person decides.** These are in `to_judge`, and are never faults: a `--config` that is
worked out when the gate runs, or that names a file that is not in the repository, parts that are
worked out when the gate runs, and a file that is not TOML. When no gate is seen to check the
advisories and something cannot be followed, what is wrong in the file is a question too. When
every gate can be followed, it is a fault, also when no gate uses the file yet.

The check does not see whether `-A` or `-W` on the command makes `cargo deny` let an advisory
through.

### How the warnings of rustdoc are denied

`compile-public-documentation` looks at the gate, and not at the comments in the code. An item
needs no comment when its name says enough. Any of these denies the warnings:

- `-D warnings` in `RUSTDOCFLAGS` or `CARGO_BUILD_RUSTDOCFLAGS`, in `build.rustdocflags` of the
  settings of cargo, or after `cargo rustdoc --`. A variable goes over the settings.
- `CARGO_BUILD_WARNINGS=deny`, or `build.warnings = "deny"` in the settings of cargo.
- `all` or `broken_intra_doc_links` at `deny` or `forbid` in `[lints.rustdoc]`, or
  `warnings = "deny"` in `[lints.rust]`, which cargo hands to rustdoc too. Each library needs
  this, in its own lints or in those of the workspace.
- `#![deny(rustdoc::all)]`, or the same for `rustdoc::broken_intra_doc_links` or `warnings`, at
  the top of each library.

`-D` with one of the two rustdoc lints counts as a flag too. A broken link is the least that the
gate has to find, so a lint such as `bare_urls` alone is not enough. `RUSTFLAGS` does not reach
rustdoc, and `cargo doc` takes no flags after a `--`.

A person judges these, in `to_judge`: flags that are worked out when the gate runs, in a
`--config` or for one target, a `cfg_attr` that denies the lints, only some libraries that deny
them, and a run that may leave a library out. The check does not see an `allow` in the source.

### What the checks on gates do not see

- Which crates a command is about. The folder of a command is compared with that of the
  project, and `--exclude` and `-p` are not compared with its crates. So a gate at the top of a
  repository that runs `cargo test` for a workspace counts for an app that has a workspace of
  its own.
- Filters on paths and branches. A workflow that runs only for some files counts.
- Whether a merge waits for the gate, and whether anybody looks at a list in
  `.hone-gates.json`.
- Settings that a step writes to `GITHUB_ENV`.
- Whether a reason to leave out a command is a good one. Text that names the command makes it
  a question for a person.

## The checks on errors, async code and native code

These four read syntax. No stable Clippy rule finds what they look for.

| Check | What refutes the intent |
| --- | --- |
| `aggregate-errors-only-at-boundaries` | A public function of a library returns the error of `anyhow` or `eyre`. |
| `document-ffi-assumptions` | A function at the border with another language has a raw pointer, and no documentation or comment is beside it. |
| `encapsulate-unsafe-behind-safe-apis` | A library makes a native function or a `static mut` public, where no name says that it is raw. |
| `keep-blocking-work-out-of-async-tasks` | Async code calls a function that blocks its thread. |

**General errors.** The public functions are those that a caller can reach, as for the
doctests. `anyhow::Result<T, Missing>` has an error of its own and is no fault. A library beside a
program, a function with the name `run`, `main` or `serve`, and a `Box<dyn Error>` are
questions, because the application can end there. The check does not see a type alias of the
crate, or what a program does inside.

**Blocking calls.** These count: `std::thread::sleep` and `park`, `std::fs` when it reads,
writes, copies or removes a tree, `TcpStream::connect` of `std`, a `Command` of `std` that is
waited for, `reqwest::blocking`, `ureq`, and `block_on` of `futures`. A name is followed through
the imports of its file. A closure that is not async counts as code that is handed over, as to
`spawn_blocking`. In `main`, and in a program that starts no second task, a call holds up nobody,
so it is a question. A file that is read in a program that is no server is one too. The check does
not see calls in the arguments of a macro such as `select!`, a function that blocks inside, or
long computations.

**Functions at the border.** That is a function in an `extern` block, or an `extern` function
with `no_mangle` or `export_name`. The text can be on the function or on its block. The check
cannot tell whether it covers the pointers, the owner and the threads. A file with safety
comments at the calls is a question. So is a binding: a generated file, a package with a
name in `-sys` or `-ffi`, and one with ten or more native functions and fewer of its own.

**Raw items for callers.** In a binding, beside a program, and in a module with a name such as
`ffi`, `sys` or `raw`, they are questions. So is each public `unsafe fn`: some callers need one.
The check does not see a native function that a `pub use` exports from a private module.

## Where Clippy is enough

`document-every-unsafe-contract` has no check here. Its record names the Clippy rule
`undocumented_unsafe_blocks`. The rule wants a comment, and a person judges what it says.

The general intent `document-public-contracts` names the Clippy rule `missing_panics_doc`, in
`pack.toml`. A signature never shows a panic, so the documentation has to.

`follow-rust-2024-unsafe-rules` names three rules of rustc: `missing_unsafe_on_extern`,
`unsafe_attr_outside_unsafe` and `unsafe_op_in_unsafe_fn`. `assay` looks for them in
`[lints.rust]`, and knows from which edition on they need no setting.

These rules look right for an intent, and are not:

| Rule | Why not |
| --- | --- |
| `missing_safety_doc` | It looks at public unsafe functions, and not at the place of a call or at `extern` blocks. |
| `missing_docs` | It also wants a comment where the name says enough. |
| `missing_errors_doc` | It wants a text for each `Result`. An error type with named variants says it in the signature. |
| `unsafe_code` | It refuses unsafe code that is needed and well wrapped. |
| `multiple_unsafe_ops_per_block` | It fires on one block with one good comment. |
| `not_unsafe_ptr_arg_deref` | It finds a small part of the ways to leak unsafe code, and Clippy denies it without being asked. |
| `await_holding_lock` | It is about a guard that is held over an `await`, and not about work that blocks. |
| `large_futures` | It is about the size of a future. No intent asks for that. |
| `map_err_ignore` | It also fires when a cause is left out on purpose, such as a poisoned lock. |
| `clone_on_ref_ptr`, `needless_pass_by_value`, `redundant_clone` | They are about style and speed, and not about who owns the data. |
| `exhaustive_enums` | It wants `non_exhaustive` on each public enum. The intent asks to keep promises, and not to make fewer. |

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
[`cli-ux` skill](../../plugins/design/skills/cli-ux/SKILL.md) tells them apart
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

## Fixtures

`rate-card/` is the reference solution (`pass/`) and the untouched skeleton (`fail/`) of a
context-mixer benchmark exercise. The others each pin one behaviour of the checks.

- `rate-card/`: 9 Rust validators; `pass/` 3 of 9 followed, and
  the other 6 look only for faults and find none. `fail/` 0 of 5 followed, the
  check on tracing finds nothing to judge, and the 3 checks that need tests to
  read are not applicable.
- `workspace-lints/`: a lint policy shared by a Cargo workspace.
- `unlisted-crates/`: crates that the workspace does not list. In
  `pass/` they hold the intents, one of them is inside another, and the copied and
  the hidden code beside them is not read. In `fail/` every fault is in such a crate.
- `no-rule-pattern/`: the check that needs `business_rule_pattern` says so when
  a project states none.
- `test-modules/`: test modules in files of their own. In `pass/`
  every `unwrap` and `expect` is in code that only tests load, and one test writes a real file. In `fail/` the files look like
  test code and ship, and what would hold the intents is only in tests.
- `effect-facts/`: which files reach outside the process. A
  grouped `use std::{fs, ...}` does. An `ExitCode` and a file's own method named
  `open` do not.
- `test-outcomes/`: the ways a test can fail, in `pass/`. In `fail/`,
  tests that run the code and cannot fail.
- `named-failures/`: the ways a test can say which failure it expects,
  in `pass/`, with parsers that only refuse a text, which are for a person to judge. In
  `fail/`, the ways it can accept any, a guard among them, next to a parser that is no
  fault.
- `fast-layer/`: in `pass/`, tests whose names and types sound like
  the outside world and reach none of it. In `fail/`, tests that do.
- `build-suite/`: in `outside/`, tests in `tests/` that reach outside the process, one by
  itself and two through helpers, next to one that is marked with `#[ignore]`. In
  `inside/`, the marked one is the only one that the check can tell. The code under test
  reads the disk in another, which the check does not see.
- `public-doctests/`: in `documented/`, a library with a doctest on each function that a
  caller can reach. In `missing/`, examples that rustdoc does not compile, a method with
  none, and documentation from another file. In `beside-a-program/`, libraries with a
  program: one that another package depends on, and one that only a person can judge.
- `stated-reasons/`: in `pass/`, every `expect` and `unreachable!`
  says why the code cannot fail. In `fail/`, the messages name the failure, are
  empty, or are held somewhere else. What Clippy refuses is there too, and is not
  among the findings.
- `gates/`: how the gates of one small library are read. In `complete/`, they run
  everything. In `narrow/`, only the tests. In `only-mentioned/`, commands in a comment, after
  `echo`, in a step that is off, and ones whose failure stops nothing. In
  `a-script-out-of-sight/` and `a-workflow-from-elsewhere/`, gates that cannot be followed. In
  `tasks/`, a Makefile and an alias of cargo that can. In `a-gate-file/`, a
  `.hone-gates.json`. In `part-of-the-policy/`, `cargo deny check` without its part on
  advisories. In `default-settings/`, a `deny.toml` that says nothing of unmaintained or unsound crates. In
  `ignored-without-a-reason/`, one that ignores advisories and does not say why. The one of
  `complete/` is in `.cargo/`, and gives its reasons in each of the ways that count.
- `denied-warnings/`: the ways to deny warnings, and the runs of Clippy that see only a part.
- `documentation-gate/`: gates that build the documentation. The warnings are denied in the
  environment in `workflow/` and `gate-file/`, and by a lint in `lints/`. In `workflow/` a public
  function has no comment, and needs none. In `not-denied/`, nothing stops on a warning. In
  `no-gate/` and `gate-in-a-comment/`, no gate builds it. `only-a-program/` has no library.
- `oldest-rust/`: the ways a gate can use the declared Rust version, and a
  `rust-toolchain.toml` that puts another in its place.
- `workspace-versions/`, `edition-resolver/`, `format-style/`, `lock-files/` and
  `async-runtime/`: what the manifests, the lock file and the settings of rustfmt say.
- `build-cache/` and `doctests-beside-nextest/`: caches of something else or of a part, and
  test commands that leave the doctests out.
- `unsafe-code/`: unsafe code that Miri runs, or that no gate looks at, and native code with and
  without a sanitizer.
- `fuzz-targets/`: targets that run on a timetable, that are only built, or that a service runs.
- `library-features/`, `published-api/` and `one-runtime/`: what a library promises its callers,
  and the ways to keep it.
- `general-errors/`: an error of `anyhow` at the edge of a program, in a library, and between
  them.
- `blocking-calls/`: async code that waits for its runtime, and async code that blocks.
- `native-border/`: native functions with a text and a safe function around them, and without.
- `unparsed/`: in `some/`, a file that does not parse next to one with a
  fault. In `gateway/`, a crate that would hold the intent if every file could be read. In
  `none/`, no file parses, so there is no verdict.
- `diagnostic-output/`: in `pass/`, a program that speaks to the
  person who runs it, next to a library that traces. In `fail/`, diagnostic
  messages that are printed or logged. In `interpolated/`, trace events with their
  data in the text. In `quiet/`, no diagnostic messages at all.
