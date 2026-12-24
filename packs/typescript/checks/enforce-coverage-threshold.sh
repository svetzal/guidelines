#!/bin/sh
# Validator for craftsperson/typescript/enforce-coverage-threshold.
#
# A gate measures the coverage of the tests, and stops below a threshold.
#
# The check is in lib/gate-coverage.ts, and the invocation protocol in
# ../../../checks/README.md.

check=enforce-coverage-threshold
case $0 in */*) here=${0%/*} ;; *) here=. ;; esac
. "$here/lib/run.sh"
