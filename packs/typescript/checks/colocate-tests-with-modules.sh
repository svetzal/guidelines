#!/bin/sh
# Validator for craftsperson/typescript/colocate-tests-with-modules and
# craftsperson/typescript/bun-cli/colocate-module-tests.
#
# The spec of a module is in the same folder as the module.
#
# The check is in lib/test-places.ts, and the invocation protocol in
# ../../../checks/README.md.

check=colocate-tests-with-modules
case $0 in */*) here=${0%/*} ;; *) here=. ;; esac
. "$here/lib/run.sh"
