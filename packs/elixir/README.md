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
    term_decoders.ex     the check on data that is decoded as Erlang terms
    browser_pipelines.ex the check on the plugs of pipelines that serve pages
    upload_names.ex      the check on the names that uploads are stored under
    migrations.ex        what the migrations do, one after the other
    timestamps.ex        the check on schemas without timestamps
    foreign_keys.ex      the check on foreign keys without an index
    css.ex               the style sheets of the project, without their comments
    styles.ex            the check on `@apply`
    tailwind_sources.ex  the check on where Tailwind 4 looks for classes
    comments.ex          the comments in Elixir code
    documents.ex         the lines of Markdown files that name something
    paths.ex             paths in a repository
    mix_file.ex          what a `mix.exs` says: settings, aliases, dependencies
    requirements.ex      the check on requirements without an upper end
    date_packages.ex     the check on packages for dates
    releases.ex          the check on Distillery
    repository.ex        the repository around a project, and its files with gates
    yaml.ex, shell.ex    the parts of YAML and of the shell that gates use
    workflows.ex         the jobs and steps of a workflow or an action of GitHub
    commands.ex          what a command starts: Mix, a script, an image, a tool
    effect.ex            whether a failure stops the gate
    gates.ex             the model of the gates: every command that they come to
    gate_verdict.ex      the answers that the checks of gates share
    git_ignore.ex        which files git leaves alone
    formatting.ex, compiler_warnings.ex, credo_gate.ex, dialyzer_gate.ex, docs_gate.ex,
    dependency_audit.ex, dependency_lifecycle.ex, coverage.ex, sobelow_gate.ex
                         the checks on what the gates run
    plt_cache.ex         the check on the cache for Dialyzer
    toolchains.ex        which Elixir and OTP a job has
    pinned_toolchain.ex  the check on versions that can change by themselves
    oldest_elixir.ex     the check on the oldest Elixir that `mix.exs` accepts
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
- They are written for Elixir 1.14 or newer. All have been run with 1.18, 1.19 and 1.20,
  and the checks on tests, tasks, evaluations, atoms and changesets with 1.14 and 1.17 too.
  With an older one there is no verdict, and the first line of stderr says so. Without an
  `elixir` command, that line comes from `env`. `assay calibrate` then shows it in each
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
only for the packages named in the code. HEEx and EEx templates are read only for `@apply`.

### How the Elixir checks read gates

A gate is what stops work that is not good enough. The checks take it from two places:

- `.hone-gates.json`, without the gates that have `"required": false`
- the workflows of GitHub, without those that only start by hand or on a schedule. The
  two checks on audits of dependencies count a schedule too

Both are read in the folder of the project and in the folders above it, up to the root of
the repository. A gate above counts when it runs in the folder of the project, by
`cd web && mix test` or a `working-directory`.

From there the checks follow aliases in `mix.exs`, `mix do`, `mix cmd`, shell scripts of the
repository with their arguments, `sh -c`, `mise exec --` and its like, the scripts of
`package.json`, workflows and composite actions of the repository, and the `RUN` lines of a
Dockerfile that a gate builds. `gates.ex` has the one model of this, and every check of
gates uses it. An alias or a script that no gate starts is no gate.

| What a gate has | What it counts for |
|-----------------|--------------------|
| A comment, an `echo`, a step with `if: false` | Nothing |
| `\|\| true`, `continue-on-error`, a pipe that hides the failure | It runs and stops nothing, so it does not count. The evidence says why |
| `if:` with a condition, a workflow that another one calls, PowerShell | It counts, and the evidence says what is not certain |
| `make`, `python3 script.py`, a Mix task of the project itself, a function in an alias, a workflow or action from elsewhere with a name that can be a check | It cannot be followed |
| Git hooks, and the files of other services such as `.gitlab-ci.yml` | They cannot be followed |

The answers are:

- **Refuted** when the gates lack what the intent asks and all of them could be followed, or
  when there are no gates.
- **`null`** when they lack it and something could not be followed. The evidence says what,
  and a reader is asked to look there.
- **`null`** when a gate does what is asked. The evidence names it. A gate in a file does not
  show that its last run passed.

Only `cache-dialyzer-project-plt` and `pin-elixir-otp-in-ci` can answer `true`. What those
two intents ask for is in files, and nothing else.

`mix.exs` is read and not run. A setting that it works out is a question.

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
  keeps in its state or what a database holds. It does not know `EEx.compile_string` or a
  command of the operating system.
- `decode-untrusted-data-without-execution`: a value from outside that reaches
  `:erlang.binary_to_term`, followed in the same way. A project keeps its own terms in
  files, so a value from a file is listed only. With `:safe` a call is listed too, because
  that option refuses new atoms and lets functions through.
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

- `phoenix/preserve-default-web-security-middleware`: a pipeline of a router that accepts
  HTML and lacks `put_secure_browser_headers`, or that fetches the session and lacks
  `protect_from_forgery`. It is listed only when a comment stands with the pipeline, when a
  pipeline that goes with it has the plug, or when other code of the project calls it.
  It does not judge what the headers say.
- `phoenix/generate-safe-upload-filenames`: the `client_name` of an upload entry or the
  `filename` of a `Plug.Upload` that reaches `Path.join` or a function of `File` in the same
  function, through variables, text and functions such as `String.downcase`.
  `Path.extname` is fine. After any other function, `Path.basename` included, it is listed:
  the name can be safe and still be the same for two files. A `client_name` in a function
  that has nothing of uploads is the name of a client.
  It does not follow the name into another function, or into the key of a cloud store.
- `phoenix/timestamp-persisted-schemas`: a schema without `timestamps()` and without fields
  for both times, when a migration here creates its table. One of the two times, a table from
  elsewhere, and a macro that can add fields are listed.
- `phoenix/index-query-critical-fields`: a column that a migration adds with `references`,
  when no index or primary key starts with it after the last migration. Renames and drops
  count, and `down` does not. SQL, and names that the code works out, are listed when they
  can be the index. With MySQL the check does not apply, because MySQL makes these indexes.
  It does not know which other columns the queries filter by.

The checks of gates look for these commands. Each also lists the other Mix projects of the
workspace that no gate does this for.

- `require-clean-formatting`: `mix format --check-formatted`, or `mix format` with a
  `git diff --exit-code` after it.
- `treat-compiler-warnings-as-errors`: `mix compile --warnings-as-errors`, or
  `warnings_as_errors: true` in `elixirc_options`. Mix passes over the misspelled
  `--warning-as-errors`, and the evidence says so. `mix test --warnings-as-errors` is about
  test files only. When nothing compiles for the test environment, that is a question.
- `enforce-zero-credo-warnings`: `mix credo --strict`, or `strict: true` in `.credo.exs`,
  without an option that leaves rules out. A `credo:disable` comment without words that say
  why, on it or in the ten lines above it, is a fault whatever the gates run.
- `run-static-type-analysis`: `mix dialyzer`, without `--ignore-exit-status`.
- `keep-documentation-aligned`: `mix docs`.
- `audit-dependency-vulnerabilities`: `mix deps.audit`. `mix hex.audit` is a question,
  because only a newer Hex looks for vulnerabilities with it.
- `track-dependency-lifecycle-risk`: `mix hex.audit` in any workflow, gate, alias or Markdown
  file, or a service such as Dependabot. A fault only when there is none of these.
- `enforce-behavioral-coverage-threshold`: `mix test --cover` for the whole suite,
  `mix test.coverage` or `mix coveralls`. Mix has a threshold of 90 when `mix.exs` sets none.
  ExCoveralls has none until `coveralls.json` has a `minimum_coverage`. `--export-coverage`
  compares nothing. Another tool is a question.
- `phoenix/scan-phoenix-security-statically`: `mix sobelow` with `--exit`, or with an `exit`
  in `.sobelow-conf`, for medium findings or lower. Without it Sobelow prints its findings
  and passes. What the settings and `.sobelow-skips` leave out is a question.

These read files next to the gates:

- `cache-dialyzer-project-plt`: `priv/plts` in the settings for Dialyxir, in a `.gitignore`
  and in an `actions/cache` of each job with `mix dialyzer`, with `hashFiles` of `mix.lock`
  in the key. It does not apply when no workflow runs Dialyzer.
- `pin-elixir-otp-in-ci`: the versions in `erlef/setup-beam`, in the image of the job, or in
  the file that an action reads. `1.18` and `27` stand for the newest of their line, so they
  are faults. So is a version that differs from the one in `.tool-versions` or `mise.toml`.
  `27.3.4` without `version-type: strict` can become `27.3.4.1`, which is a question. What a
  Dockerfile builds has a toolchain of its own and does not count.
- `preserve-elixir-1-14-compatibility`: the lowest version in `elixir:` of `mix.exs`, and
  whether a job of a workflow compiles or tests with it. `.hone-gates.json` runs with the
  Elixir of whoever starts it, so it shows nothing here.
- `pin-production-dependency-versions`: a requirement such as `>= 0.0.0`, for a dependency
  that is not only for development or tests, and an application without a `mix.lock` in git.
  `phx.new` writes `{:postgrex, ">= 0.0.0"}`, and that is a fault too: the intent asks for an
  upper end. Git without a tag or commit is a question.
- `minimize-date-time-dependencies`: Timex and five older packages like it. One that a
  comment beside it or a Markdown file names is a question, and so are Datix and
  DateTimeParser, which parse. `tzdata` and `tz` are fine: Elixir has no time zones.
- `deploy-with-mix-releases`: Distillery without a comment beside it.
- `phoenix/keep-custom-css-explicit`: `@apply` in a style sheet or a template, outside
  `priv/static`, `vendor` and comments.
- `phoenix/preserve-tailwind-v4-source-discovery`: `@config` or a `tailwind.config.js` next
  to the import of Tailwind 4, an `@source` for a folder that is not there, and
  `source(none)` with no `@source` that covers the `_web` folder with the templates of the
  same Mix project. It does not apply to Tailwind 3.

### Rules of Credo that look right and are not

`assay` reads which rules `.credo.exs` switches on. It does not read their parameters. An
intent names a rule only when the rule finds the faults of the intent and leaves sound code
alone. `distinguish-predicates-from-guards` names one. These were tried on samples and on 13
projects, and are not named:

| Rule | For | Why not |
|------|-----|---------|
| `Warning.UnusedEnumOperation` and the other `Unused...Operation` | `bind-expression-results` | They miss a variable that is bound again in a branch, and flag `Map.fetch!` that is there to raise |
| `Refactor.VariableRebinding` | `bind-expression-results` | It flags every variable that is bound twice, which is ordinary code |
| `Refactor.AppendSingleItem` | `build-lists-by-prepending` | Nearly all it finds is one append outside any loop |
| `Warning.UnsafeToAtom` | `prevent-unbounded-atom-creation` | It flags each call, whatever it is given |
| `Warning.MixEnv` | `deploy-with-mix-releases` | It flags `Mix.env` in Mix tasks, where Mix is always there |
| `Refactor.PassAsyncInTestCases` | `let-fast-tests-use-the-sandboxed-database` | It wants the option written, also where the default is right |
| `Readability.ModuleDoc` | `keep-documentation-aligned` | It asks for text, and not for text that is true |
| `Readability.StrictModuleLayout` | `organize-module-apis-for-discovery` | It is about the order of `use` and `alias`, and not of functions |
| `Readability.WithSingleClause`, `Refactor.WithClauses` | `model-recoverable-errors-explicitly` | They look for a `with` that is one too many, and not for a missing one |

### What has no check yet

The syntax shows part of these, and a check on it can be written:

- A process or a list: `avoid-process-dictionary-state`,
  `start-test-processes-under-supervision`, `build-lists-by-prepending`,
  `bound-concurrent-enumeration`, `isolate-batch-task-failures`
- The names of old functions: `phoenix/use-current-phoenix-navigation-apis`,
  `phoenix/use-current-heex-component-apis`
- The layers of a project: `phoenix/preserve-inward-web-dependency-direction`,
  `phoenix/put-gateways-at-boundaries-beyond-the-database`,
  `phoenix/enforce-validation-at-app-and-db-layers`,
  `phoenix/make-multi-step-writes-atomic`, `phoenix/validate-upload-types-server-side`

These need a reader for HEEx first: `phoenix/render-collections-with-comprehensions`,
`phoenix/normalize-forms-with-to-form`, `phoenix/preserve-stream-dom-contract`,
`phoenix/make-hook-dom-ownership-explicit`,
`phoenix/isolate-liveview-javascript-in-hooks` and
`phoenix/bundle-assets-through-app-entrypoints`.

The compiler or Phoenix itself refuses most of what
`access-lists-with-list-aware-operations`, `phoenix/obey-liveview-callback-contracts` and
`phoenix/preserve-heex-interpolation-semantics` are about. The rest is for tests or a person.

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
- `gates/`: `whole/` has all that the checks of gates ask for. In `hollow/`, commands that
  look right and let faults through. `indirect/` reaches Mix by way of a script, an action
  and another workflow, `scheduled/` by the clock and by hand, `unfollowed/` by `make`, and
  `no-gates/` not at all.
- `gates-above/`: the gates are above two projects, and run for one of them.
- `plt-cache/`, `toolchains/` and `coverage/`: one arm for each way to be right, wrong or in
  doubt.
- `dependencies/`: in `bounded/`, requirements with an upper end and a package for dates
  with a reason. In `open/`, the faults. `package/` is no application, and `legacy/` says
  why it has Distillery.
- `style-sheets/`: in `raw/`, the style sheet of `phx.new` with rules of its own. In
  `applied/`, `@apply` and settings of Tailwind 3. `everywhere/` has no `source(none)`, and
  `two-projects/` has a style sheet for each of two Mix projects.
- `outside-terms/`: in `quiet/`, terms from a file, safe decoders and fixed data. In
  `fail/`, terms from a request.
- `pipelines/`: in `pass/`, pipelines with the plugs, and some with a reason or a
  partner. In `fail/`, one lacks each plug. `api-only/` serves no pages.
- `upload-names/`: in `pass/`, a UUID with the extension, a name that a function cleans, and
  a client who is a customer. In `fail/`, the name in a path. `no-uploads/` has none.
- `tables/`: in `pass/`, schemas and foreign keys with renames, a join table and an index in
  SQL. In `fail/`, one schema without timestamps, a key that is second in its index, and one
  whose index a later migration drops. `no-tables/` has none.
