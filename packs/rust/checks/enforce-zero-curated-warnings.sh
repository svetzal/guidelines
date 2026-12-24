#!/bin/sh
# Validator for craftsperson/rust/enforce-zero-curated-warnings.
#
# A gate runs Clippy on all targets and features, and a warning stops it.
#
# The check is in adherence/src/checks/zero_warnings.rs, and the invocation protocol in
# ../../../checks/README.md.

intent=craftsperson/rust/enforce-zero-curated-warnings
case $0 in */*) here=${0%/*} ;; *) here=. ;; esac
. "$here/adherence/run.sh"
