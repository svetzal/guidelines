#!/bin/sh
# Validator for craftsperson/typescript/guard-required-react-context.
#
# No type hides that the provider of a context is missing.
#
# The check is in lib/react.ts, and the invocation protocol in
# ../../../checks/README.md.

check=guard-required-react-context
case $0 in */*) here=${0%/*} ;; *) here=. ;; esac
. "$here/lib/run.sh"
