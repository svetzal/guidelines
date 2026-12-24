#!/bin/sh
# Validator for craftsperson/rust/encapsulate-unsafe-behind-safe-apis.
#
# No library gives its callers a raw native function or a static mut.
#
# The check is in adherence/src/checks/safe_apis.rs, and the invocation protocol in
# ../../../checks/README.md.

intent=craftsperson/rust/encapsulate-unsafe-behind-safe-apis
case $0 in */*) here=${0%/*} ;; *) here=. ;; esac
. "$here/adherence/run.sh"
