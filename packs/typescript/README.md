# The TypeScript pack

What the catalogue has for TypeScript and for command-line tools on Bun: the intents of the
language and the tool, the validators that decide from source whether a project holds
them, and the fixtures that prove the validators. It needs Node.js 22.18, 23.6 or newer,
or Bun, and no package. It checks no general intent yet, so it has no `pack.toml`.

[checks/README.md](../../checks/README.md) has the protocol that every validator follows,
and says how to add one and how to calibrate.

## Layout

```
packs/typescript/
  intents/               the intents that are TypeScript's and Bun's own
  checks/<slug>.sh       one executable entry point per validator
  checks/lib/            the program behind them
    run.sh               finds Node.js or Bun, and runs one check
    main.ts              reads the arguments, prints a verdict or a reason
    disk.ts              lists and reads files, finds the repository, and writes to stdout;
                         the only code that touches the disk
    protocol.ts          the arguments, the settings and the document of one run
    verdict.ts           the shapes of the answers that a check can give
    tree.ts              the files of a project, and the file that an import loads
    tokens.ts            splits code into tokens, JSX included, and says where it is in doubt
    source-text.ts       the code, strings, comments and imports of a file, from its tokens
    syntax.ts            the calls, types, imports and functions of a file, from its tokens
    test-files.ts        which files are tests, and which of those are browser tests
    packages.ts          what each package.json says about the tests
    patterns.ts          the globs and regular expressions that find tests
    runner-settings.ts   the settings of Jest, Vitest and Playwright
    discovery.ts         whether a runner finds a spec
    test-names.ts        the check on the names of tests
    test-places.ts       the check on the places of tests
    json.ts, yaml.ts     read JSON, JSON with comments, and the YAML of a workflow
    repository.ts        the repository around a project, and the files with its gates
    workflows.ts         the scripts of a GitHub workflow, and when and where they run
    shell.ts             the commands in a script, and whether a failure stops it
    programs.ts          what a command starts, behind `npx`, `bun run` and the like
    gates.ts             all that the gates run, and what cannot be followed
    gate-verdict.ts      makes a verdict from what the gates run and lack
    gate-lint.ts         the checks on Biome
    gate-types.ts        the check on the compiler
    gate-audit.ts        the check on the audit of dependencies
    gate-coverage.ts     the checks on coverage, with coverage-settings.ts
    gate-executables.ts  the checks on compiled programs, with executables.ts
    suppressions.ts      the comments that hide problems of Biome and the compiler
    bun-capabilities.ts  the check on what Bun has itself
    code-verdict.ts      picks the code to read, and makes a verdict from what is in it
    module-mocks.ts      the check on tests that replace a module
    claimed-data.ts      the check on decoded JSON that is given a type
    abstract-classes.ts  the checks on abstract classes
    subprocesses.ts      the checks on programs that the code starts
    http-status.ts       the check on `fetch`
    react.ts             the checks on contexts, components and hooks
    fake-tree.ts, fake-repository.ts, check-cases.ts
                         a project and a repository in memory, and a table of cases, for the specs
    *_spec.ts            the specs, each beside its module
  fixtures/<set>/        what the validators are proven on
```

`colocate-tests-with-modules.sh` and `validate-untrusted-boundaries.sh` validate two intents
each, because the one for Bun asks the same as the one for TypeScript.

## How the checks run

- The program is TypeScript that has only types to take out, so Node.js and Bun run it as
  it is. It imports nothing but its own files and the built-in modules of Node.js.
- `run.sh` takes `node` when that can run TypeScript without a flag, and `bun` when it
  cannot. With neither there is no verdict, and the first line of stderr says so. Both give
  the same output. They have been run with Node.js 24.24 and 26.15, and Bun 1.5.
- The options that a person has set for their own programs, such as `NODE_OPTIONS`, have no
  effect. Nothing is written to disk, a cache of Node.js or Bun included.
- Nothing in the workspace is run: no gate, no script and no settings of a tool.

The specs touch no disk. After a change, run them with both:

```bash
node --test 'packs/typescript/checks/lib/*_spec.ts'
bun test packs/typescript/checks/lib
```

There is no `tsconfig.json`, because the program needs none to run. To look for errors in
the types, give `tsc` the options `strict`, `erasableSyntaxOnly`, `verbatimModuleSyntax`,
`allowImportingTsExtensions` and `noEmit`, and the types of Node.js.

## Which files the checks read

Every file below the workspace counts, except those in:

- hidden folders, and a git repository inside the workspace
- `node_modules`, `vendor`, `third_party`, `deps`, `target`, `_build`, `fixtures` and
  `testdata`, which Alloy leaves out too
- `dist`, `build` and `coverage`, which tools write
- `__fixtures__`, `__mocks__` and `__snapshots__`, which hold what tests use

The checks do not read `.gitignore`, so a generated test in another folder counts.

A test file is TypeScript or JavaScript with a name such as `pricing.test.ts`,
`pricing.spec.ts`, `pricing_test.ts` or `pricing_spec.ts`, with any of the extensions `ts`,
`tsx`, `mts`, `cts`, `js`, `jsx`, `mjs` and `cjs`. In `__tests__`, a file with another name
is one when it calls `describe`, `it`, `suite` or `test` at the start of a line. The rest there
is help for tests. A declaration file such as `pricing.d.ts` is neither a test nor a module.

### How the checks read code

There is no parser. `tokens.ts` splits a file into words, strings, templates, regular
expressions, JSX and signs, and joins the two ends of each bracket. `syntax.ts` finds calls,
types, imports and functions in that. So the checks do not take a comment, a string or the
text of an element for code. They can miss what is written in an unusual way.

A `/` can divide or start a regular expression, and a `<` can compare, start a type or start
JSX. What comes before it decides, and for `<` the extension of the file too. Now and then that
is not certain, as in `x = a ? b : { c } / 2 / y`. And some files do not add up, because
a bracket, string or element is not closed. Then a check of code reports **nothing** from that
file. It names the file, the line and the reason, and asks a reader to look there. It does
so only for a file that holds what the check looks for.

The checks of code read what the project runs. Apart from the one on module mocks, they
leave out tests, folders that help tests, such as `test-support` and `testing`, the settings of
tools, stories, and files with `.min.` in their name.

The checks of gates also read files **above the workspace**, up to the folder with `.git`,
because the gates of one app are often at the root of its repository. They read there only
the files that say what gates run, the `package.json` files that those start, and the
settings of Biome and of coverage. Without `.git` they stay in the workspace, and so they do
for a project in a folder such as `fixtures`. The evidence names a file above the workspace,
and no location does.

## How the checks read gates

A gate is what stops work that is not good enough. The checks take it from two places:

- `.hone-gates.json`, without the gates that have `"required": false`
- the workflows of GitHub, without those that only start by hand or on a schedule

From there they follow the scripts of `package.json`, `npm`, `npx`, `pnpm`, `yarn`, `bun`,
`bunx`, `sh -c`, `cd` and `working-directory`. A script that no gate starts is no gate.

| What a gate has | What it counts for |
|-----------------|--------------------|
| A comment, an `echo`, a step with `if: false` | Nothing |
| `\|\| true`, `continue-on-error`, a pipe that hides the failure | It runs and stops nothing, so it does not count. The evidence says why |
| `if:` with a condition, a workflow that another one calls, PowerShell | It counts, and the evidence says what is not certain |
| A script file, a workflow or action from elsewhere, `make`, `turbo`, `cargo run` and other programs that run what their own files say | It cannot be followed |
| Git hooks, and the files of other services such as `.gitlab-ci.yml` and `netlify.toml` | They cannot be followed |

The answers are:

- **Refuted** when the gates lack what the intent asks and all of them could be followed, or
  when there are no gates. A comment in the code that hides a problem is a fault too,
  whatever the gates do.
- **`null`** when they lack it and something could not be followed. The evidence says what,
  and a reader is asked to look there.
- **`null`** when a gate does what is asked. The evidence names it. A gate in a file does not
  show that its last run passed.

`yaml.ts` and `shell.ts` read only the parts of YAML and the shell that they are sure of.
They give up on the rest, and then the file or command cannot be followed.

## What each check sees

Each looks for faults a reader would agree with, and answers `null` when it finds none.
Where the files leave a doubt, it reports no fault, and lists the place for a reader.

### `name-tests-as-specifications`

A test file with a name that does not end in `_spec` is a fault. The evidence and the
signals say what the name should be.

A spec that its runner does not find is a fault too, because such a spec never runs and
nothing says so. The location is the file with the settings, or the `package.json` when
there is none. By default the runners look for these, and none matches `pricing_spec.ts`:

| Runner | Default | From |
|--------|---------|------|
| Jest | all in `__tests__`, and `**/?(*.)+(spec\|test).?([mc])[jt]s?(x)` | [testMatch](https://jestjs.io/docs/configuration#testmatch-arraystring) |
| Vitest | `**/*.{test,spec}.?(c\|m)[jt]s?(x)` | [include](https://vitest.dev/config/include) |
| Playwright | `**/*.@(spec\|test).?(c\|m)[jt]s?(x)` | [testMatch](https://playwright.dev/docs/api/class-testconfig#test-config-test-match) |

`bun test` finds `_spec` by itself. The rules are:

- The nearest `package.json` above a spec says which runner runs it: the one that a script
  starts, or else the one among the dependencies. A browser test belongs to Playwright.
  When nothing shows the runner, the evidence says so, and that is no fault.
- The settings are those in that package and in the packages above it: `jest.config.*`,
  `vitest.config.*`, `vite.config.*`, `playwright.config.*` and the like, the key `jest` in
  `package.json`, the file after `--config` in a script, and the files of the project that
  any of these take in. When one pattern of any of them matches the spec, it is found.
- The check reads the patterns, and does not only look for the text `_spec`. So
  `**/*[._]spec.ts` is enough. A comment, or a pattern for coverage, is not.
- A script that starts the runner and has `_spec` in it counts as finding the specs.
- When a pattern is worked out by code, or comes from a package such as `@shop/jest-preset`,
  the check cannot know it. It lists the specs for a reader.

It does not see a folder that the settings leave out, such as one outside `testDir`, or a
list of files that `node --test` is given.

### `colocate-tests-with-modules`

The spec of a module is in the folder of the module. The check looks at the place and not
at the spelling: `pricing.test.ts` beside `pricing.ts` is in the right place, and the other
check is about its name. The extensions can differ, `gateway.integration_spec.ts` can be of
`gateway.ts`, and `tax/tax_spec.ts` can be of `tax/index.ts`. A module can be a `.vue`,
`.svelte` or `.astro` file too.

A spec in another folder is a fault when all of this holds:

- one module in the same package has the name, and no other does
- the spec loads it: itself, through an alias that ends in its name, or through the package
  or an index above it
- its name is not `index`
- it does not import an assertion library or a test runner. A module that does is a
  contract that specs share, and not what they test.

When only a part of it holds, the spec is listed for a reader. So is a spec without a module
of its name, such as one about several modules. A module in a folder `test`, `tests`,
`__tests__`, `spec`, `specs` or `e2e` helps tests, and only a spec beside it is its spec.

Browser tests are of no one module, so they are left out. A test is one when it imports
something that runs from `@playwright/test`, or gets its `test` from a helper of the project
that does. The check does not see that through an alias such as `@/fixtures`. Then the
test is listed, because it loads no module of its name. When every test is a browser test,
the check does not apply.

A module without a spec beside it is mentioned, and is no fault: a file with only types, one
that only exports others, and a thin gateway need none.

### `apply-consistent-formatting`

A gate runs `biome check`, `biome ci` or `biome format` on code of the project. With `--write`
Biome repairs the files and passes, so that counts only when a gate runs
`git diff --exit-code` too. It does not count when the settings switch the formatter off.
Another formatter does not count, because the intent asks for Biome.

### `require-zero-lint-warnings`

A gate runs `biome check`, `biome ci` or `biome lint` with `--error-on-warnings`. Without that
option Biome passes with warnings. It does with `--diagnostic-level=error` too, because that
leaves warnings out before they are counted. Another linter does not count.

### `gate-on-clean-lint-and-format`

It asks for both of the above, and looks at the `biome-ignore` comments. Biome refuses one
without a reason, but takes `biome-ignore lint:` and `biome-ignore lint/style:`. Those hide
every problem, or a group of them, so each is a fault.

### `gate-on-clean-typecheck`

A gate runs `tsc`, `tsgo`, `vue-tsc` or `svelte-check`, without an option such as `--noCheck`.
A `@ts-ignore`, `@ts-expect-error` or `@ts-nocheck` needs its reason in the comment, or in a
comment just above it. A project in JavaScript is looked at when it has a `tsconfig.json`.

### `audit-known-dependency-vulnerabilities`

A gate runs `npm audit`, and a moderate finding stops it. So `--audit-level=high` is a fault,
and an audit that runs only on a schedule stops no change. For `bun audit`, `pnpm audit`,
`osv-scanner` and the like the check asks a reader, because the intent names `npm audit`. It
does not apply when no `package.json` has a dependency.

### `enforce-coverage-threshold` and `gate-regressions-with-coverage`

A gate runs the tests, measures the coverage, and has a threshold to compare it with. The
check knows Jest, Vitest, `bun test`, `node --test`, `c8` and `nyc`, with their options
and settings. When a part of the settings comes from a package, it asks a reader. The second
check is for Bun, and only `bun test` counts there. The first does not apply when there are no
tests, or only browser tests.

### `smoke-test-compiled-executable`

When a script or a gate runs `bun build --compile`, a gate has to build the program and
start the file that comes out. When none does and code names that file, such as a test that
starts it, the check asks a reader. It does not apply when nothing is compiled.

### `preserve-cross-platform-execution`

The systems that a program is for come from `--target`, from the matrix of a workflow, and from
`os` in `package.json`. A gate has to start the program on each one. `runs-on` says where a
workflow runs, and nothing says it of `.hone-gates.json`, which runs on one computer. The
check does not look at kinds of processor. It does not apply when nothing names a system.

### `reuse-bun-runtime-capabilities`

A dependency of the program is a fault when Bun does all of it, such as `node-fetch`, `rimraf`
and `tsx`. For one that Bun has something like, such as `semver` and `yaml`, and for every
other dependency, the check asks a reader. Development dependencies are left alone.

Tests that use another runner or other assertions are a fault. For `node:test` the check asks
a reader. Browser tests with Playwright are left out.

Neither is a fault when a paragraph of a document names the package together with Bun. Then a
reader is asked whether that is a good reason. The lists of packages are in
`bun-capabilities.ts`. They need a look when Bun gets something new.

### `inject-boundary-dependencies`

A test that replaces a module of the project is a fault: `vi.mock`, `vi.doMock`, `jest.mock`
and the like, `mock.module` of `bun:test` and `node:test`, with a path that starts with `./`,
`../`, `/`, `~`, `#` or `@/`. For a package or a module of Node.js the check asks a reader.
A test of a gateway can need that, and any other test cannot. It asks for `{ spy: true }` too,
which keeps the code of the module.

### `validate-untrusted-boundaries`

Decoded JSON with a type that nothing has looked at is a fault. That is `JSON.parse(text)`,
`await response.json()` or `await Bun.file(path).json()` with `as Config` or `<Config>`, or in
`const config: Config = ..`. `unknown` claims nothing, and `any` is for the rule
`noExplicitAny` of Biome. JSON that the same file made with `JSON.stringify` is only copied.

The check asks a reader when:

- the type leaves much open, such as `Record<string, unknown>` and `Partial<Config>`
- the code looks at the value after that, with `typeof`, `in`, `isConfig(..)` and the like
- the type is a text or a number, or the text comes from a `package.json`

It does not see a claim that is made further on, one in a JSDoc comment, or one that a function
makes with its own result type, such as `return JSON.parse(text);`.

### `use-interfaces-for-contracts` and `compose-through-interfaces`

For the first, an abstract class with only abstract members is a fault, because an interface
says the same. When it has code too, the check asks a reader. It also asks when the project
uses Angular or NestJS, which find things by their class.

The second is for command-line tools on Bun, and rules out every abstract class in code that
runs in production. The check asks about an abstract class for errors, and about a class that
extends another one of the project.

### `bound-subprocess-lifetime` and `check-subprocess-exit-status`

They look at `Bun.spawn`, `Bun.spawnSync` and the functions of `node:child_process`, also
under another name or behind `promisify`. They do not look at `Bun.$`, at packages such as
`execa`, or at a gateway that is handed over.

A call without `timeout` or `signal` is a fault when its options are all to be seen. The check
asks a reader when they are not, when the file has a timer or a `kill`, when other code gets
the process, when a person has the terminal, and for code in folders such as `scripts/`.

For the status, a fault is a result of which only the output is used, a call that nothing takes
the result of, and `await child.exited;` without a look at the number. `execSync`, `execFileSync`
and what `promisify` makes throw for a bad status, so they are fine. The check does not
see whether that error is caught and forgotten.

### `check-http-failures-before-decoding`

`fetch` and then `.json()` without a look at `ok` or `status` is a fault. `deps.fetch`,
`fetchFn` and `fetchImpl` count too. A response that goes to another function counts as looked
at. The check asks a reader when the look comes after the JSON is decoded, when the code finds
the failure in the body, such as `data.error`, and when the body is taken as text.

### `guard-required-react-context`

A context that starts with a claim is a fault: `createContext({} as Session)`, `null as any`,
`null!`. So is `useContext(Session)!`, and `useContext(Session) as Value` for a context that can
be empty. The check asks a reader about a context that starts with an object of its own, and
about one that can be empty and is read where nothing throws.

### `type-component-props-explicitly`

A component is a function with a capital letter, at the top of a `.tsx` file, with JSX in it.
Props without a type, or with `any`, are a fault. A type on the constant, on `memo<..>` or on
`forwardRef<..>` is enough, and so is one that has no name of its own.

### `type-custom-hook-results-explicitly`

An exported hook that gives a result and does not declare its type is a fault. The check asks
a reader about a hook that only its own file uses, and about one that gives just what
another hook gives. A hook without a result needs no type.

## Why these are no rules of a linter

Biome has no stable rule for any of the last eleven. `useExplicitType` asks for a type on every
function, and `noUnsafeTypeAssertion` refuses every assertion. Both are in `nursery`.

## What has no check, and why

`monitor-outdated-dependencies` asks that a report of outdated packages is reviewed as a part
of a dependency review. No gate has to do that: a person can, and so can a service that is set
up outside the repository. A check of gates would call a project wrong that does as it is asked.

## Fixtures

Each set pins one behaviour of the checks.

- `spec-names/`: in `pass/`, names that end in `_spec`, next to files that only look like
  tests, and tests in folders that are not read. In `fail/`, the other ways to name a test.
  `none/` has no test.
- `spec-discovery/`: packages with a runner each. In `found/`, the ways to tell a runner
  about `_spec`. In `missed/`, runners that keep to their defaults or are told something
  else. In `hidden/`, settings from a package.
- `spec-places/`: in `pass/`, specs beside their modules, and those that only a reader can
  place. In `fail/`, specs in `test/` and `__tests__/`. In `browser/`, only browser tests.
  `none/` has no test.
- `biome-gates/`: `pass/` has gates that stop for all that Biome finds, and
  `monorepo/apps/shop/` has them above its folder. `warnings/` lets warnings through,
  `unenforced/` has scripts and steps that stop nothing, `unknown/` has gates that cannot be
  followed, and `blanket/` has comments that hide too much. `none/` has no code.
- `type-gates/`: `pass/`, comments without a reason in `unexplained/`, no gate for the compiler
  in `untyped/`, and nothing to compile in `none/`.
- `audit-gates/`: `pass/`, an audit that lets findings through in `lenient/`, another tool in
  `other/`, and no dependencies in `none/`.
- `coverage-gates/`: thresholds in `jest/` and `bun/`, none in `uncompared/`, no coverage in
  `unmeasured/`, settings from a package in `hidden/`, and only browser tests in `browser/`.
- `executable-gates/`: `pass/`, a program that is started on one system in `untried/`, one that
  no gate starts in `unstarted/`, and nothing compiled in `none/`.
- `bun-capabilities/`: `pass/`, packages that Bun makes needless in `replaceable/`, the same with
  a written reason in `explained/`, and neither packages nor tests in `none/`.
- `module-mocks/`: fakes that are handed over in `pass/`, with a gateway that replaces a
  module of Node.js. Modules of the project in `replaced/`. No test in `none/`.
- `claimed-data/`: schemas and copies in `pass/`, claims in `claimed/`, a file that the check
  cannot read in `unreadable/`, and no JSON in `none/`.
- `abstract-classes/`: an interface in `pass/`, abstract classes in `abstract/`, a family of
  errors in `errors/`, and no class in `none/`.
- `subprocesses/`: limits and status in `pass/`, neither in `careless/`, and nothing started in
  `none/`.
- `http-status/`: `pass/`, no look at the status in `unseen/`, and no request in `none/`.
- `react/`: `pass/`, with an apostrophe and code in the text of an element. Claims and
  missing types in `loose/`. No React in `none/`.
