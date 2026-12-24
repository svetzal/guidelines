#!/bin/sh
# Validator for craftsperson/typescript/bun-cli/gate-on-clean-typecheck.
#
# A gate runs the TypeScript compiler, and each comment that hides an error has a reason.
#
# The check is in lib/gate-types.ts, and the invocation protocol in
# ../../../checks/README.md.

check=gate-on-clean-typecheck
case $0 in */*) here=${0%/*} ;; *) here=. ;; esac
. "$here/lib/run.sh"
