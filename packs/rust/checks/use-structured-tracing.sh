#!/bin/sh
# Validator for craftsperson/rust/use-structured-tracing.
#
# Production code emits tracing events with named fields and contains no print macros.
#
# The check is in adherence/src/checks/tracing.rs, and the invocation protocol in
# ../../../checks/README.md.

intent=craftsperson/rust/use-structured-tracing
case $0 in */*) here=${0%/*} ;; *) here=. ;; esac
. "$here/adherence/run.sh"
