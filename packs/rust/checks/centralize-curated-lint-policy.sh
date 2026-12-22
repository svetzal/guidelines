#!/bin/sh
# Validator for craftsperson/rust/centralize-curated-lint-policy.
#
# Cargo.toml declares [lints] or [workspace.lints], with every workspace member
# inheriting the shared policy.
#
# The check is in adherence/src/checks/lint_policy.rs, and the invocation protocol in
# ../../../checks/README.md.

intent=craftsperson/rust/centralize-curated-lint-policy
case $0 in */*) here=${0%/*} ;; *) here=. ;; esac
. "$here/adherence/run.sh"
