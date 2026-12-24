#!/bin/sh
# Validator for craftsperson/typescript/validate-untrusted-boundaries.
#
# Decoded JSON gets its type from a look at its shape, and not from a claim. The intent for
# Bun, craftsperson/typescript/bun-cli/validate-runtime-boundaries, asks the same.
#
# The check is in lib/claimed-data.ts, and the invocation protocol in
# ../../../checks/README.md.

check=validate-untrusted-boundaries
case $0 in */*) here=${0%/*} ;; *) here=. ;; esac
. "$here/lib/run.sh"
