#!/bin/sh
# Validator for craftsperson/rust/use-results-for-recoverable-library-errors.
#
# Public fallible functions return Result, and outside test scope the message of every
# expect and unreachable says why the code cannot fail. Clippy looks for unwrap, panic,
# todo and unimplemented: the record names its rules.
#
# The check is in adherence/src/checks/result_errors.rs, and the invocation protocol in
# ../../../checks/README.md.

intent=craftsperson/rust/use-results-for-recoverable-library-errors
case $0 in */*) here=${0%/*} ;; *) here=. ;; esac
. "$here/adherence/run.sh"
