#!/bin/sh
# Validator for craftsperson/rust/avoid-new-async-std-usage.
#
# No Cargo.toml here has a dependency on async-std, and neither has a package in
# Cargo.lock.
#
# The check is in adherence/src/checks/async_std.rs, and the invocation protocol in
# ../../../checks/README.md.

intent=craftsperson/rust/avoid-new-async-std-usage
case $0 in */*) here=${0%/*} ;; *) here=. ;; esac
. "$here/adherence/run.sh"
