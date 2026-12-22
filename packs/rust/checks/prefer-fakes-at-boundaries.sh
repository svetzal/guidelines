#!/bin/sh
# Validator for craftsperson/rust/prefer-fakes-at-boundaries.
#
# Tests substitute a collaborator by implementing a project-owned trait with an in-
# memory fake rather than intercepting library internals.
#
# The check is in adherence/src/checks/test_fakes.rs, and the invocation protocol in
# ../../../checks/README.md.

intent=craftsperson/rust/prefer-fakes-at-boundaries
case $0 in */*) here=${0%/*} ;; *) here=. ;; esac
. "$here/adherence/run.sh"
