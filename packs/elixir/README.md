# The Elixir pack

What the catalogue has for Elixir and Phoenix: the intents of the language and the
framework, the validators that decide from source whether a project holds them, and the
fixtures that prove the validators. It needs the `elixir` command, no Hex package or Mix
project, and nothing of another language.

[checks/README.md](../../checks/README.md) has the protocol that every validator follows,
and says how to add one and how to calibrate.

## Layout

```
packs/elixir/
  pack.toml              the general intents that this pack checks
  intents/               the intents that are Elixir's and Phoenix's own
  checks/<slug>.exs      one executable entry point per validator
  checks/lib/            the modules behind them, for Elixir 1.14 or newer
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
  fixtures/<set>/        what the validators are proven on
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
  an `elixir` command, that line comes from `env`. `assay calibrate` then shows it in each
  Elixir and Phoenix row and fails.
- The text of a syntax error comes from the parser, and so does its line. Another version
  of Elixir can say it in another way.
- A file that does not parse is named in `signals.files_that_cannot_be_parsed` and in
  the evidence, and the check goes on without it. When none parses there is no verdict.
- The modules have no tests of their own. The fixture sets prove them. After a change,
  format them and look for warnings, which a run does not show:

```bash
mix format packs/elixir/checks/*.exs packs/elixir/checks/lib/*.ex
elixirc --warnings-as-errors -o "$(mktemp -d)" packs/elixir/checks/lib/*.ex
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

## Fixtures

Each set pins one behaviour of the checks.

- `test-outcomes/`: the ways an ExUnit test can fail, in `pass/`. In
  `fail/`, tests that run the code and cannot fail.
- `named-failures/`: the ways an ExUnit test can say which failure it
  expects, in `pass/`. In `fail/`, the ways it can accept any.
- `process-signals/`: in `pass/`, tests that wait for a signal, next to
  a slow stub and a loop that waits for a port. In `fail/`, sleeps and loops, in tests
  and in their helpers. In `no-processes/`, nothing to wait for.
- `outside-values/`: in `quiet/`, calls that run code or make atoms from
  what the project holds, from a value that is looked up first, or from an unknown
  origin. In `fail/`, the ways in from outside.
- `held-tasks/`: in `pass/`, tasks that something holds. In `fail/`,
  tasks that nobody hears of or waits for without end. `no-tasks/` has none, and holds a
  file that raises when it is compiled and settings for an Elixir that does not exist.
- `unparsed/`: in `some/`, a file that does not parse next to one with a
  fault. In `none/`, no file parses, so there is no verdict.
- `contexts/`: in `pass/`, a web layer that calls contexts, with names
  that only look like a repository. In `fail/`, the ways to a repository, by way of
  aliases, imports and the project's own `use`. `no-database/` has no repository.
- `cast-fields/`: in `pass/`, the owner is set by the code, dropped from
  the parameters or replaced in them. In `fail/`, a request reaches it. `no-casts/` has
  no changeset.
