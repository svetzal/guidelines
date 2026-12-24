import { checkComposition, checkContracts } from "./abstract-classes.ts";
import { checkBunCapabilities } from "./bun-capabilities.ts";
import { checkClaimedData } from "./claimed-data.ts";
import { checkAudit } from "./gate-audit.ts";
import { checkBunCoverage, checkCoverage } from "./gate-coverage.ts";
import { checkPlatforms, checkSmokeTest } from "./gate-executables.ts";
import { checkFormatting, checkLintAndFormat, checkLintWarnings } from "./gate-lint.ts";
import { checkTypes } from "./gate-types.ts";
import type { Project } from "./gate-verdict.ts";
import { checkHttpStatus } from "./http-status.ts";
import { checkModuleMocks } from "./module-mocks.ts";
import { checkContexts, checkHooks, checkProps } from "./react.ts";
import { checkExitStatus, checkLifetimes } from "./subprocesses.ts";
import { checkTestNames } from "./test-names.ts";
import { checkTestPlaces } from "./test-places.ts";
import type { Tree } from "./tree.ts";
import type { Verdict } from "./verdict.ts";

/** One run of a check: its arguments, its settings and the document that it prints. */

/** A reason why there is no verdict, in one plain sentence. */
export class Refusal extends Error {
  override readonly name = "Refusal";
}

/** Most checks need only the files of the project. Those of gates need what is around it. */
export type Check = (tree: Tree, project: Project) => Verdict;

export type Request = {
  readonly check: Check;
  readonly workspace: string;
  readonly config: string | undefined;
};

const CHECKS: ReadonlyMap<string, Check> = new Map<string, Check>([
  ["apply-consistent-formatting", checkFormatting],
  ["audit-known-dependency-vulnerabilities", checkAudit],
  ["bound-subprocess-lifetime", checkLifetimes],
  ["check-http-failures-before-decoding", checkHttpStatus],
  ["check-subprocess-exit-status", checkExitStatus],
  ["compose-through-interfaces", checkComposition],
  ["enforce-coverage-threshold", checkCoverage],
  ["gate-on-clean-lint-and-format", checkLintAndFormat],
  ["gate-on-clean-typecheck", checkTypes],
  ["gate-regressions-with-coverage", checkBunCoverage],
  ["guard-required-react-context", checkContexts],
  ["inject-boundary-dependencies", checkModuleMocks],
  ["preserve-cross-platform-execution", checkPlatforms],
  ["require-zero-lint-warnings", checkLintWarnings],
  ["reuse-bun-runtime-capabilities", checkBunCapabilities],
  ["smoke-test-compiled-executable", checkSmokeTest],
  ["type-component-props-explicitly", checkProps],
  ["type-custom-hook-results-explicitly", checkHooks],
  ["use-interfaces-for-contracts", checkContracts],
  ["validate-untrusted-boundaries", checkClaimedData],
  ["name-tests-as-specifications", checkTestNames],
  ["colocate-tests-with-modules", checkTestPlaces],
]);

/** Reads `<check> --workspace <folder> [--config <file>]`. */
export function parseRequest(words: readonly string[]): Request {
  const [name = "", ...rest] = words;
  const check = CHECKS.get(name);
  if (check === undefined)
    throw new Refusal(`There is no TypeScript check with the name "${name}".`);
  const options = new Map<string, string>();
  for (let at = 0; at < rest.length; at += 2) {
    const [option = "", value] = rest.slice(at, at + 2);
    if ((option !== "--workspace" && option !== "--config") || value === undefined)
      throw new Refusal(
        `Use this check with --workspace <folder> --config <file>, not "${rest.join(" ")}".`,
      );
    options.set(option, value);
  }
  const workspace = options.get("--workspace");
  if (workspace === undefined) throw new Refusal("This check needs --workspace <folder>.");
  return { check, workspace, config: options.get("--config") };
}

/** No check has a setting, but a file that is no JSON object is a mistake to report. */
export function validateConfig(path: string, text: string): void {
  let config: unknown;
  try {
    config = JSON.parse(text);
  } catch {
    throw new Refusal(`--config ${path} is not JSON.`);
  }
  if (typeof config !== "object" || config === null || Array.isArray(config))
    throw new Refusal(`--config ${path} must hold a JSON object.`);
}

export const documentOf = (verdict: Verdict): string => `${JSON.stringify(verdict)}\n`;
