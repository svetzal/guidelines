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
    disk.ts              lists and reads files, and writes to stdout; the only code that
                         touches the disk
    protocol.ts          the arguments, the settings and the document of one run
    verdict.ts           the shapes of the answers that a check can give
    tree.ts              the files of a project, and the file that an import loads
    source-text.ts       tells code, strings, regular expressions and comments apart
    test-files.ts        which files are tests, and which of those are browser tests
    packages.ts          what each package.json says about the tests
    patterns.ts          the globs and regular expressions that find tests
    runner-settings.ts   the settings of Jest, Vitest and Playwright
    discovery.ts         whether a runner finds a spec
    test-names.ts        the check on the names of tests
    test-places.ts       the check on the places of tests
    fake-tree.ts         a project in memory, for the specs
    *_spec.ts            the specs, each beside its module
  fixtures/<set>/        what the validators are proven on
```

`colocate-tests-with-modules.sh` validates two intents, because the one for Bun asks the
same as the one for TypeScript.

## How the checks run

- The program is TypeScript that has only types to take out, so Node.js and Bun run it as
  it is. It imports nothing but its own files and the built-in modules of Node.js.
- `run.sh` takes `node` when that can run TypeScript without a flag, and `bun` when it
  cannot. With neither there is no verdict, and the first line of stderr says so. Both give
  the same output. They have been run with Node.js 24.24 and 26.15, and Bun 1.5.
- The options that a person has set for their own programs, such as `NODE_OPTIONS`, have no
  effect. Nothing is written to disk, a cache of Node.js or Bun included.
- Nothing in the workspace is run, and neither are the settings of its test runner.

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

There is no parser. The checks tell comments and strings from code, and no more. So they
can miss what is written in an unusual way.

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
