#!/bin/sh
# Validator for craftsperson/typescript/inject-boundary-dependencies.
#
# No test replaces a module of the project, so code is handed what it depends on.
#
# The check is in lib/module-mocks.ts, and the invocation protocol in
# ../../../checks/README.md.

check=inject-boundary-dependencies
case $0 in */*) here=${0%/*} ;; *) here=. ;; esac
. "$here/lib/run.sh"
