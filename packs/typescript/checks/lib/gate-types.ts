import { type Fault, judge, lackOf, type Project, reaches, runsThat } from "./gate-verdict.ts";
import type { Run } from "./gates.ts";
import { optionOf } from "./programs.ts";
import { undocumentedTypeSuppressions } from "./suppressions.ts";
import { isSource } from "./test-files.ts";
import type { Tree } from "./tree.ts";
import { count, listed, notApplicable, type Verdict } from "./verdict.ts";

const COMPILERS = /^(?:tsc|tsgo|vue-tsc|svelte-check)$/;
/** With one of these the compiler looks for no error, or does not end. */
const CHECKS_NOTHING =
  /^(?:--help|-h|--init|--listFilesOnly|--noCheck|--showConfig|--version|-v|--watch|-w)$/;

/**
 * craftsperson/typescript/bun-cli/gate-on-clean-typecheck: a gate runs the compiler, and
 * each comment that hides an error of it says why.
 */
export function checkTypes(tree: Tree, project: Project): Verdict {
  const hasTypes = tree.files.some((path) => isSource(path) && /\.[cm]?tsx?$/.test(path));
  // The compiler can look at JavaScript too, when a project has settings for it.
  if (!hasTypes && !tree.files.some((path) => /(?:^|\/)tsconfig\.json$/.test(path)))
    return notApplicable({ typescript_files: 0 }, "there is no TypeScript and no tsconfig.json");
  const { counted, lost } = runsThat(project.gates, (run) => checksTypes(tree, project, run));
  return judge(project, {
    runs: counted,
    lacks: counted.length > 0 ? [] : lackOf("no gate stops for an error in the types", lost),
    faults: hiddenErrors(tree),
    limit:
      "A check cannot tell whether the last run of the gate passed, which files tsconfig.json leaves out, or whether the reason for a hidden error is a good one.",
  });
}

function checksTypes(tree: Tree, { repository }: Project, { words, folder }: Run): boolean {
  if (!COMPILERS.test(words[0] ?? "") || words.some((word) => CHECKS_NOTHING.test(word)))
    return false;
  const settings = optionOf(words, "-p", "--project")?.replace(/[^/]*\.json$/, "");
  const sources = tree.files.filter(isSource);
  return reaches(
    repository,
    sources,
    folder,
    settings === undefined || settings === "" ? [] : [settings],
  );
}

function hiddenErrors(tree: Tree): Fault[] {
  const places = undocumentedTypeSuppressions(tree);
  if (places.length === 0) return [];
  const names = places.map(({ where, line }) => `${where}:${line}`);
  return [
    {
      text: `${count(places.length, "comment")} that ${places.length === 1 ? "hides" : "hide"} an error of the compiler and ${places.length === 1 ? "gives" : "give"} no reason: ${listed(names)}`,
      places,
    },
  ];
}
