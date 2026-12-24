#!/bin/sh
# Validator for craftsperson/typescript/use-interfaces-for-contracts.
#
# A contract without code is an interface and no abstract class.
#
# The check is in lib/abstract-classes.ts, and the invocation protocol in
# ../../../checks/README.md.

check=use-interfaces-for-contracts
case $0 in */*) here=${0%/*} ;; *) here=. ;; esac
. "$here/lib/run.sh"
