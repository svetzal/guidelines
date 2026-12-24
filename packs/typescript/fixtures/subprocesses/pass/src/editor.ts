/** A person ends the editor, so only a reader can tell whether it needs a limit. */
export function edit(editor: string, file: string): boolean {
  const result = Bun.spawnSync([editor, file], { stdio: ["inherit", "inherit", "inherit"] });
  return result.exitCode === 0;
}
