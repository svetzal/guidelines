import { readRepository, readText, readTree, writeOut } from "./disk.ts";
import { gatesOf } from "./gates.ts";
import { documentOf, parseRequest, Refusal, validateConfig } from "./protocol.ts";

/** Prints one verdict, or says on stderr in one line why there is none. */
try {
  const { check, workspace, config } = parseRequest(process.argv.slice(2));
  if (config !== undefined) validateConfig(config, orRefuse(config, readText));
  const tree = orRefuse(workspace, readTree);
  const repository = readRepository(workspace);
  writeOut(documentOf(check(tree, { repository, gates: gatesOf(repository) })));
} catch (error) {
  const reason = error instanceof Error ? error.message : String(error);
  process.stderr.write(`${reason.replace(/\s*\n\s*/g, " ")}\n`);
  process.exitCode = 1;
}

/** Node.js and Bun do not word the error of the system in the same way. */
function orRefuse<Content>(path: string, read: (path: string) => Content): Content {
  try {
    return read(path);
  } catch {
    throw new Refusal(`${path} cannot be read.`);
  }
}
