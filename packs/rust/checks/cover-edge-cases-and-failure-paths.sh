#!/bin/sh
# Validator for craftsperson/cover-edge-cases-and-failure-paths.
#
# A Rust test of a failure says which failure it expects, rather than accepting any.
#
# The check is in adherence/src/checks/failures_named.rs, and the invocation protocol in
# ../../../checks/README.md.

intent=craftsperson/cover-edge-cases-and-failure-paths
case $0 in */*) here=${0%/*} ;; *) here=. ;; esac
. "$here/adherence/run.sh"
