#!/bin/sh
# Validator for craftsperson/typescript/bun-cli/check-subprocess-exit-status.
#
# The code looks at how each program ends that it starts.
#
# The check is in lib/subprocesses.ts, and the invocation protocol in
# ../../../checks/README.md.

check=check-subprocess-exit-status
case $0 in */*) here=${0%/*} ;; *) here=. ;; esac
. "$here/lib/run.sh"
