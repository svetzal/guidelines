#!/bin/sh
# Validator for craftsperson/typescript/bun-cli/smoke-test-compiled-executable.
#
# A gate builds the executable with `bun build --compile`, and starts it.
#
# The check is in lib/gate-executables.ts, and the invocation protocol in
# ../../../checks/README.md.

check=smoke-test-compiled-executable
case $0 in */*) here=${0%/*} ;; *) here=. ;; esac
. "$here/lib/run.sh"
