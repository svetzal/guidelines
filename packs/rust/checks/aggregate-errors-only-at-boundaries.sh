#!/bin/sh
# Validator for craftsperson/rust/aggregate-errors-only-at-boundaries.
#
# No public function of a library returns an error of anyhow or eyre.
#
# The check is in adherence/src/checks/general_errors.rs, and the invocation protocol in
# ../../../checks/README.md.

intent=craftsperson/rust/aggregate-errors-only-at-boundaries
case $0 in */*) here=${0%/*} ;; *) here=. ;; esac
. "$here/adherence/run.sh"
