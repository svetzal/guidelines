#!/bin/sh
# Validator for craftsperson/test-observable-behavior.
#
# Every Rust test asserts an outcome: it can fail when the behavior it runs is wrong.
#
# The check is in adherence/src/checks/tests_assert.rs, and the invocation protocol in
# ../../../checks/README.md.

intent=craftsperson/test-observable-behavior
case $0 in */*) here=${0%/*} ;; *) here=. ;; esac
. "$here/adherence/run.sh"
