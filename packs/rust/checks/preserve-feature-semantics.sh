#!/bin/sh
# Validator for craftsperson/rust/preserve-feature-semantics.
#
# A gate builds a published library with each of its features.
#
# The check is in adherence/src/checks/features.rs, and the invocation protocol in
# ../../../checks/README.md.

intent=craftsperson/rust/preserve-feature-semantics
case $0 in */*) here=${0%/*} ;; *) here=. ;; esac
. "$here/adherence/run.sh"
