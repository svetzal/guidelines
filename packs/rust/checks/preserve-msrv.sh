#!/bin/sh
# Validator for craftsperson/rust/preserve-msrv.
#
# A gate builds and tests with the rust-version that the packages declare.
#
# The check is in adherence/src/checks/oldest_rust.rs, and the invocation protocol in
# ../../../checks/README.md.

intent=craftsperson/rust/preserve-msrv
case $0 in */*) here=${0%/*} ;; *) here=. ;; esac
. "$here/adherence/run.sh"
