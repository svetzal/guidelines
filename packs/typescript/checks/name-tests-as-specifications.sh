#!/bin/sh
# Validator for craftsperson/typescript/name-tests-as-specifications.
#
# The name of every test file ends in `_spec`, and the settings of Jest, Vitest and
# Playwright find that name.
#
# The check is in lib/test-names.ts, and the invocation protocol in
# ../../../checks/README.md.

check=name-tests-as-specifications
case $0 in */*) here=${0%/*} ;; *) here=. ;; esac
. "$here/lib/run.sh"
