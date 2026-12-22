#!/bin/sh
# Validator for craftsperson/rust/isolate-functional-core-from-effects.
#
# Modules that hold the business rules perform no filesystem, network, process, or
# environment access, and the effectful read lives in a module of its own.
#
# The check is in adherence/src/checks/functional_core.rs, and the invocation protocol in
# ../../../checks/README.md.

intent=craftsperson/rust/isolate-functional-core-from-effects
case $0 in */*) here=${0%/*} ;; *) here=. ;; esac
. "$here/adherence/run.sh"
