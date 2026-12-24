#!/bin/sh
# Validator for craftsperson/typescript/apply-consistent-formatting.
#
# A gate checks the formatting with Biome, and stops for code that it would change.
#
# The check is in lib/gate-lint.ts, and the invocation protocol in
# ../../../checks/README.md.

check=apply-consistent-formatting
case $0 in */*) here=${0%/*} ;; *) here=. ;; esac
. "$here/lib/run.sh"
