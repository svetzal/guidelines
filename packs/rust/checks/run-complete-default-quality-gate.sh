#!/bin/sh
# Validator for craftsperson/rust/run-complete-default-quality-gate.
#
# The gates run each command of the default gate, or the project writes about the one
# that they leave out.
#
# The check is in adherence/src/checks/quality_gate.rs, and the invocation protocol in
# ../../../checks/README.md.

intent=craftsperson/rust/run-complete-default-quality-gate
case $0 in */*) here=${0%/*} ;; *) here=. ;; esac
. "$here/adherence/run.sh"
