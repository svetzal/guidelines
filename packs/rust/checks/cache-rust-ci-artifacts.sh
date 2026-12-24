#!/bin/sh
# Validator for craftsperson/rust/cache-rust-ci-artifacts.
#
# A job that compiles the code for a change keeps what Cargo downloaded and built.
#
# The check is in adherence/src/checks/ci_cache.rs, and the invocation protocol in
# ../../../checks/README.md.

intent=craftsperson/rust/cache-rust-ci-artifacts
case $0 in */*) here=${0%/*} ;; *) here=. ;; esac
. "$here/adherence/run.sh"
