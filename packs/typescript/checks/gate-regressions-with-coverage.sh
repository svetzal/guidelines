#!/bin/sh
# Validator for craftsperson/typescript/bun-cli/gate-regressions-with-coverage.
#
# A gate runs `bun test` with coverage, and stops below a threshold.
#
# The check is in lib/gate-coverage.ts, and the invocation protocol in
# ../../../checks/README.md.

check=gate-regressions-with-coverage
case $0 in */*) here=${0%/*} ;; *) here=. ;; esac
. "$here/lib/run.sh"
