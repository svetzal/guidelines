#!/bin/sh
# Validator for craftsperson/typescript/bun-cli/preserve-cross-platform-execution.
#
# A gate starts the executable on every system that it is built for.
#
# The check is in lib/gate-executables.ts, and the invocation protocol in
# ../../../checks/README.md.

check=preserve-cross-platform-execution
case $0 in */*) here=${0%/*} ;; *) here=. ;; esac
. "$here/lib/run.sh"
