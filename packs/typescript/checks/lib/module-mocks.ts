import { judgeCode, placeAt, readCode } from "./code-verdict.ts";
import {
  callsOf,
  fullName,
  importedNames,
  indexesIn,
  type Range,
  type Syntax,
  textAt,
} from "./syntax.ts";
import { isSource, isTestHelp, testFiles } from "./test-files.ts";
import type { Tree } from "./tree.ts";
import { notApplicable, type Place, type Verdict } from "./verdict.ts";

/** What replaces a module in the loader, by the full name of the call. */
const REPLACES_A_MODULE =
  /^(?:(?:vitest#)?vi\.(?:mock|doMock)|(?:@jest\/globals#)?jest\.(?:mock|doMock|setMock|unstable_mockModule)|(?:bun:test|test)#mock\.module|test(?:#\w+)?\.mock\.module)$/;

const OWN =
  "A test replaces a module of the project, so the code under test has a dependency that nobody can hand it.";
const PACKAGE =
  "A test replaces a package or a module of the runtime. Look whether it tests the gateway for that. Any other code can be handed a gateway.";
const SPIED =
  "A test watches a module that keeps its own code. Look whether the dependency can be a parameter.";

type Mock = Place & { readonly what: "own" | "package" | "spied" };

/** craftsperson/typescript/inject-boundary-dependencies: no test replaces a module. */
export function checkModuleMocks(tree: Tree): Verdict {
  const tests = testFiles(tree).map(({ path }) => path);
  if (tests.length === 0) return notApplicable({ test_files: 0 }, "there is no test file");
  const help = tree.files.filter((path) => isSource(path) && isTestHelp(path));
  const paths = [...new Set([...tests, ...help])];
  const code = readCode(tree, paths, /\b(?:mock|doMock|setMock|unstable_mockModule)\b/);
  const mocks = code.syntaxes.flatMap(mocksIn);
  const at = (what: Mock["what"]): Place[] => mocks.filter((one) => one.what === what);
  return judgeCode({
    signals: { test_files: tests.length, module_mocks: mocks.length },
    faults: [{ places: at("own"), text: OWN }],
    questions: [
      { places: at("package"), text: PACKAGE },
      { places: at("spied"), text: SPIED },
    ],
    code,
    clean: `none of the ${tests.length} test file(s) replaces a module of the project`,
    limit:
      "A check cannot tell whether each consumer is handed its collaborators, or whether a test shows it with a fake.",
  });
}

function mocksIn(syntax: Syntax): Mock[] {
  const imported = importedNames(syntax);
  return callsOf(syntax)
    .filter(({ names }) => {
      // The context of a test of Node.js has a mock too, and any name.
      const isOfContext = usesNodeTest(imported) && names.slice(-2).join(".") === "mock.module";
      return REPLACES_A_MODULE.test(fullName(names, imported)) || isOfContext;
    })
    .map(({ start, args }) => ({ ...placeAt(syntax, start), what: replacedBy(syntax, args) }));
}

function replacedBy(syntax: Syntax, [module, options]: readonly Range[]): Mock["what"] {
  if (options !== undefined && indexesIn(options).some((at) => isSpy(syntax, at))) return "spied";
  // The name is the first text in `"./tax.ts"` and in `import("./tax.ts")`.
  const name = indexesIn(module ?? [0, 0]).find((at) => /^["'`]/.test(textAt(syntax, at)));
  const isOwn = name !== undefined && /^.(?:\.{1,2}\/|[/~#]|@\/)/.test(textAt(syntax, name));
  return isOwn ? "own" : "package";
}

const usesNodeTest = (imported: ReadonlyMap<string, string>): boolean =>
  [...imported.values()].some((from) => /^test(?:#|$)/.test(from));

/** `{ spy: true }` */
const isSpy = (syntax: Syntax, index: number): boolean =>
  textAt(syntax, index) === "spy" && textAt(syntax, index + 2) === "true";
