#!/bin/sh
# Validator for craftsperson/typescript/bun-cli/gate-on-clean-lint-and-format.
#
# A gate runs the linter and the formatter of Biome and stops for a warning, and each
# `biome-ignore` for the linter names a rule.
#
# The check is in lib/gate-lint.ts, and the invocation protocol in
# ../../../checks/README.md.

check=gate-on-clean-lint-and-format
case $0 in */*) here=${0%/*} ;; *) here=. ;; esac
. "$here/lib/run.sh"
