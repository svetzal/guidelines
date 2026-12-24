#!/bin/sh
# Validator for craftsperson/typescript/require-zero-lint-warnings.
#
# A gate runs the linter of Biome with `--error-on-warnings`, so that a warning stops it.
#
# The check is in lib/gate-lint.ts, and the invocation protocol in
# ../../../checks/README.md.

check=require-zero-lint-warnings
case $0 in */*) here=${0%/*} ;; *) here=. ;; esac
. "$here/lib/run.sh"
