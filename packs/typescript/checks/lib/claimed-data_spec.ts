import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { cases, outcomeOf } from "./check-cases.ts";
import { checkClaimedData } from "./claimed-data.ts";

describe("checkClaimedData", () => {
  const path = "src/config.ts";

  cases(checkClaimedData, path, "fault", [
    "const a = JSON.parse(text) as Config;",
    "const a = JSON.parse(\n  text.replace(')', '('), // )\n) as Config;",
    "const a = (JSON.parse(text)) as Config;",
    "const a = <Config>JSON.parse(text);",
    "const a = JSON.parse(text) as unknown as Config;",
    "const a = JSON.parse(text)! as Config;",
    "const a: Config = JSON.parse(text);",
    "const a: { name: string }[] = await response.json();",
    "return (JSON.parse(text) as Config).name;",
    "const load = <T>(): T => JSON.parse(text) as T;",
    "const a = (await response.json()) as Config;",
    "const a = (await Bun.file(path).json()) as Config;",
    "const a = (await (await fetch(url)).json()) as Config;",
    "say(`${(JSON.parse(text) as Config).name}`);",
  ]);

  cases(checkClaimedData, path, "question", [
    "const a = JSON.parse(text) as Record<string, unknown>;",
    "const a = JSON.parse(text) as Partial<Config>;",
    "const a = JSON.parse(text) as { name?: string; size?: number };",
    "const a = JSON.parse(text) as Config; if (typeof a.name !== 'string') throw new Error();",
    "const a = JSON.parse(text) as Config; if (!isConfig(a)) throw new Error();",
    "const a = Config.parse(JSON.parse(text) as Config);",
    "const a = JSON.parse(text) as string;",
    "const a = JSON.parse(read('package.json')) as Package;",
  ]);

  cases(checkClaimedData, path, "nothing", [
    "const a = JSON.parse(text) as unknown;",
    "const a: unknown = JSON.parse(text);",
    "const a = Config.parse(JSON.parse(text));",
    "const a = check(JSON.parse(text)) as Config;",
    "const a = JSON.parse(text).items as Item[];",
    "const a = 'JSON.parse(text) as Config'; JSON.parse(text);",
  ]);

  cases(checkClaimedData, path, "not applicable", [
    "const a = JSON.parse(JSON.stringify(b)) as Config;",
    "const text = JSON.stringify(b); const a = JSON.parse(text) as Config;",
    "// JSON.parse(text) as Config",
    "response.json({ ok: true });",
  ]);

  it("leaves tests and what helps them alone", () => {
    const source = "const a = JSON.parse(text) as Config;";
    for (const other of ["src/a_spec.ts", "test/help.ts", "test-support/help.ts", "a.config.ts"])
      assert.equal(outcomeOf(checkClaimedData, { [other]: source }), "not applicable");
  });
});
