#!/bin/sh
# Validator for craftsperson/rust/preserve-async-runtime.
#
# No package always depends on two async runtimes, unless the project writes about it.
#
# The check is in adherence/src/checks/async_runtime.rs, and the invocation protocol in
# ../../../checks/README.md.

intent=craftsperson/rust/preserve-async-runtime
case $0 in */*) here=${0%/*} ;; *) here=. ;; esac
. "$here/adherence/run.sh"
