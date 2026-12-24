#!/bin/sh
# Validator for craftsperson/typescript/check-http-failures-before-decoding.
#
# The code looks at the status of a response before it decodes the JSON.
#
# The check is in lib/http-status.ts, and the invocation protocol in
# ../../../checks/README.md.

check=check-http-failures-before-decoding
case $0 in */*) here=${0%/*} ;; *) here=. ;; esac
. "$here/lib/run.sh"
