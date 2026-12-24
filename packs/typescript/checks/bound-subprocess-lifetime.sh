#!/bin/sh
# Validator for craftsperson/typescript/bun-cli/bound-subprocess-lifetime.
#
# A program that another one starts is stopped when it hangs.
#
# The check is in lib/subprocesses.ts, and the invocation protocol in
# ../../../checks/README.md.

check=bound-subprocess-lifetime
case $0 in */*) here=${0%/*} ;; *) here=. ;; esac
. "$here/lib/run.sh"
