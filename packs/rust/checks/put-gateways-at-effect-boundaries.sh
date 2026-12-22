#!/bin/sh
# Validator for craftsperson/rust/put-gateways-at-effect-boundaries.
#
# A project-owned gateway trait is declared, implemented by a concrete adapter, and
# depended upon by at least one module that performs no I/O.
#
# The check is in adherence/src/checks/gateway_traits.rs, and the invocation protocol in
# ../../../checks/README.md.

intent=craftsperson/rust/put-gateways-at-effect-boundaries
case $0 in */*) here=${0%/*} ;; *) here=. ;; esac
. "$here/adherence/run.sh"
