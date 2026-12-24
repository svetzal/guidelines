#!/bin/sh
# Validator for craftsperson/typescript/bun-cli/compose-through-interfaces.
#
# No code shares behavior or a contract through an abstract class.
#
# The check is in lib/abstract-classes.ts, and the invocation protocol in
# ../../../checks/README.md.

check=compose-through-interfaces
case $0 in */*) here=${0%/*} ;; *) here=. ;; esac
. "$here/lib/run.sh"
