import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { cases, outcomeOf } from "./check-cases.ts";
import { checkExitStatus, checkLifetimes } from "./subprocesses.ts";

const path = "src/git.ts";
const FROM = "import { spawn, spawnSync, exec, execFile, execFileSync } from 'node:child_process';";

describe("checkLifetimes", () => {
  cases(checkLifetimes, path, "fault", [
    "const child = Bun.spawn(['git', 'fetch']); await child.exited;",
    "const child = Bun.spawn(['git'], { cwd }); await child.exited;",
    "Bun.spawnSync({ cmd: ['git'], cwd });",
    `${FROM} execFileSync('git', args, { encoding: 'utf8' });`,
    `${FROM} execFileSync('git', args);`,
    "import * as cp from 'child_process'; cp.execSync('git fetch');",
    "const { spawnSync: run } = require('child_process'); run('git', ['fetch']);",
    `${FROM} const OPTIONS = { encoding: 'utf8' } as const; execFileSync('git', args, OPTIONS);`,
    `import { promisify } from 'node:util'; ${FROM} const run = promisify(execFile); await run('git', ['fetch']);`,
  ]);

  cases(checkLifetimes, path, "question", [
    "const child = Bun.spawn(['git']); setTimeout(() => child.kill(), 1000); await child.exited;",
    "const child = Bun.spawn(['git'], options); await child.exited;",
    "const child = Bun.spawn(['git'], { cwd, ...options }); await child.exited;",
    "export const start = () => Bun.spawn(['git']);",
    `${FROM} export const run = (a, b, c) => execFileSync(a, b, c);`,
    `${FROM} spawnSync(editor, [file], { stdio: 'inherit' });`,
    `${FROM} spawn('server', [], { detached: true }).unref();`,
  ]);

  cases(checkLifetimes, path, "nothing", [
    "Bun.spawnSync(['git'], { timeout: 1000 });",
    "Bun.spawn({ cmd: ['git'], timeout });",
    "Bun.spawn(['git'], { signal: AbortSignal.timeout(1000) });",
    `${FROM} const OPTIONS = { timeout: 1000 }; execFileSync('git', args, { ...OPTIONS, input });`,
    `${FROM} exec('git fetch', { timeout: 1000 }, (error) => done(error));`,
  ]);

  cases(checkLifetimes, path, "not applicable", [
    "/git/.exec(text);",
    "gateway.spawn('git');",
    "import { spawn } from './gateway.ts'; spawn('git');",
    "// Bun.spawn(['git'])",
  ]);

  it("asks about the scripts of a project", () =>
    assert.equal(
      outcomeOf(checkLifetimes, { "scripts/release.ts": "Bun.spawnSync(['git']);" }),
      "question",
    ));
});

describe("checkExitStatus", () => {
  cases(checkExitStatus, path, "fault", [
    "Bun.spawnSync(['git']);",
    "const { stdout } = Bun.spawnSync(['git']);",
    "const text = Bun.spawnSync(['git']).stdout.toString();",
    "const result = Bun.spawnSync(['git']); say(result.stdout);",
    `${FROM} const result = spawnSync('git', args); return result.stdout;`,
    "const child = Bun.spawn(['git']); await child.exited; say(await read(child.stdout));",
    "const child = Bun.spawn(['git'])\nawait child.exited\nsay('done')",
    "await Bun.spawn(['git']).exited;",
    "const child = Bun.spawn(['git']); const text = await new Response(child.stdout).text();",
    `${FROM} const child = spawn('git'); child.stdout.on('data', take);`,
    `${FROM} exec('git fetch');`,
  ]);

  cases(checkExitStatus, path, "question", [
    `${FROM} spawn('server', [], { detached: true });`,
    `${FROM} const child = spawn('server'); child.unref();`,
  ]);

  cases(checkExitStatus, path, "nothing", [
    "const child = Bun.spawn(['git']); if ((await child.exited) !== 0) throw new Error();",
    "const child = Bun.spawn(['git']); await child.exited; if (child.exitCode !== 0) fail();",
    "const child = Bun.spawn(['git']); const [text, code] = await Promise.all([read(child.stdout), child.exited]);",
    "const code = await Bun.spawn(['git']).exited;",
    "const { exitCode, stdout } = Bun.spawnSync(['git']);",
    "const result = Bun.spawnSync(['git']); if (!result.success) fail();",
    "const result = Bun.spawnSync(['git']); check(result);",
    "return Bun.spawnSync(['git']);",
    "Bun.spawn(['git'], { onExit(_, code) { done(code); } });",
    `${FROM} execFileSync('git', args);`,
    `${FROM} const child = spawn('git'); child.on('close', (code) => done(code));`,
    `${FROM} exec('git fetch', (error) => done(error));`,
    `import { promisify } from 'node:util'; ${FROM} const run = promisify(execFile); await run('git');`,
  ]);
});
