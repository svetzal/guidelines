#!/bin/sh
# Validator for craftsperson/rust/preserve-edition-and-resolver.
#
# A workspace whose crates all have edition 2024 uses resolver 3.
#
# The check is in adherence/src/checks/edition_resolver.rs, and the invocation protocol in
# ../../../checks/README.md.

intent=craftsperson/rust/preserve-edition-and-resolver
case $0 in */*) here=${0%/*} ;; *) here=. ;; esac
. "$here/adherence/run.sh"
