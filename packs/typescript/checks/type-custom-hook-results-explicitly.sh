#!/bin/sh
# Validator for craftsperson/typescript/type-custom-hook-results-explicitly.
#
# Each hook that other files can use says what it gives.
#
# The check is in lib/react.ts, and the invocation protocol in
# ../../../checks/README.md.

check=type-custom-hook-results-explicitly
case $0 in */*) here=${0%/*} ;; *) here=. ;; esac
. "$here/lib/run.sh"
