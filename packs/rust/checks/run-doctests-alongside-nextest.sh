#!/bin/sh
# Validator for craftsperson/rust/run-doctests-alongside-nextest.
#
# Where a gate runs cargo nextest, a gate runs the doctests too.
#
# The check is in adherence/src/checks/doctests.rs, and the invocation protocol in
# ../../../checks/README.md.

intent=craftsperson/rust/run-doctests-alongside-nextest
case $0 in */*) here=${0%/*} ;; *) here=. ;; esac
. "$here/adherence/run.sh"
