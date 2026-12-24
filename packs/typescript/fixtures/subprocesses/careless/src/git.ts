import { spawnSync as run } from "node:child_process";

export const branch = (): string => run("git", ["branch"], { encoding: "utf8" }).stdout;

export async function fetchAll(cwd: string): Promise<void> {
  const child = Bun.spawn(["git", "fetch"], { cwd });
  await child.exited;
}
