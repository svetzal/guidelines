#!/bin/sh
# Validator for craftsperson/rust/use-purpose-specific-test-layers.
#
# Unit behaviour is exercised in inline #[cfg(test)] modules and cross-module wiring in
# tests/*.rs, so both layers are present. The tests under src stay inside their own
# process. Tests in tests/ that reach outside it and are not marked #[ignore] are listed,
# and so are public functions of a library without a doctest.
#
# The check is in adherence/src/checks/test_layers.rs, and the invocation protocol in
# ../../../checks/README.md.

intent=craftsperson/rust/use-purpose-specific-test-layers
case $0 in */*) here=${0%/*} ;; *) here=. ;; esac
. "$here/adherence/run.sh"
