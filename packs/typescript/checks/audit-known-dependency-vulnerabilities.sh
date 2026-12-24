#!/bin/sh
# Validator for craftsperson/typescript/audit-known-dependency-vulnerabilities.
#
# A gate audits the dependencies, and stops for a moderate finding or a worse one.
#
# The check is in lib/gate-audit.ts, and the invocation protocol in
# ../../../checks/README.md.

check=audit-known-dependency-vulnerabilities
case $0 in */*) here=${0%/*} ;; *) here=. ;; esac
. "$here/lib/run.sh"
