#!/bin/sh
# Validator for craftsperson/typescript/bun-cli/reuse-bun-runtime-capabilities.
#
# No dependency does only what Bun does itself, and the tests use the runner of Bun.
#
# The check is in lib/bun-capabilities.ts, and the invocation protocol in
# ../../../checks/README.md.

check=reuse-bun-runtime-capabilities
case $0 in */*) here=${0%/*} ;; *) here=. ;; esac
. "$here/lib/run.sh"
