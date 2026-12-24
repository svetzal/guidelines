#!/bin/sh
# Validator for craftsperson/rust/keep-blocking-work-out-of-async-tasks.
#
# No async code sleeps, waits for a network, or reads a file on the thread of its tasks.
#
# The check is in adherence/src/checks/blocking_calls.rs, and the invocation protocol in
# ../../../checks/README.md.

intent=craftsperson/rust/keep-blocking-work-out-of-async-tasks
case $0 in */*) here=${0%/*} ;; *) here=. ;; esac
. "$here/adherence/run.sh"
