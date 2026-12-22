# Runs one TypeScript check. An entry point in packs/typescript/checks/ sets `check` and
# `here`, the folder that it is in, and reads this file in. ../../../../checks/README.md
# has the protocol.
#
# The checks are erasable TypeScript, which Node.js and Bun both run as it is. Node.js
# does that without a flag since 22.18 and 23.6, but a build can leave it out, so this
# asks Node.js itself.

# What a person has set for their own programs: options, and folders that Node.js or Bun
# would write a cache or coverage to.
unset NODE_OPTIONS NODE_PATH NODE_COMPILE_CACHE NODE_V8_COVERAGE BUN_OPTIONS
# With 0, Bun keeps no cache of what it has transpiled.
BUN_RUNTIME_TRANSPILER_CACHE_PATH=0
export BUN_RUNTIME_TRANSPILER_CACHE_PATH

if node -e 'process.exit(process.features.typescript ? 0 : 1)' >/dev/null 2>&1; then
  exec node --disable-warning=ExperimentalWarning "$here/lib/main.ts" "$check" "$@"
fi
if bun --version >/dev/null 2>&1; then
  exec bun --no-install "$here/lib/main.ts" "$check" "$@"
fi
printf '%s\n' "The TypeScript checks need Node.js 22.18, 23.6 or newer, or Bun, and there is none on the PATH." >&2
exit 1
