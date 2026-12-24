#!/bin/sh
# Validator for craftsperson/rust/detect-memory-and-race-faults-with-sanitizers.
#
# Where a package builds native code and calls it, a gate runs the tests with a sanitizer.
#
# The check is in adherence/src/checks/sanitizers.rs, and the invocation protocol in
# ../../../checks/README.md.

intent=craftsperson/rust/detect-memory-and-race-faults-with-sanitizers
case $0 in */*) here=${0%/*} ;; *) here=. ;; esac
. "$here/adherence/run.sh"
