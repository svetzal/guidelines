#!/bin/sh
# Validator for craftsperson/rust/prevent-formatting-edition-churn.
#
# A gate runs cargo fmt --check, and rustfmt.toml has the edition of the packages.
#
# The check is in adherence/src/checks/formatting.rs, and the invocation protocol in
# ../../../checks/README.md.

intent=craftsperson/rust/prevent-formatting-edition-churn
case $0 in */*) here=${0%/*} ;; *) here=. ;; esac
. "$here/adherence/run.sh"
