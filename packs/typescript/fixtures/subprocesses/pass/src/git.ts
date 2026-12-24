import { execFileSync } from "node:child_process";

const OPTIONS = { encoding: "utf8", timeout: 10_000 } as const;

export const branch = (): string => execFileSync("git", ["branch", "--show-current"], OPTIONS);

export async function fetchAll(cwd: string): Promise<void> {
  const child = Bun.spawn(["git", "fetch"], { cwd, timeout: 60_000 });
  if ((await child.exited) !== 0) throw new Error("git fetch failed");
}

// No limit on this one: Bun.spawnSync(["git", "log"])
export const wordsOf = (text: string): string[] => /(\w+)/.exec(text)?.slice(1) ?? [];
