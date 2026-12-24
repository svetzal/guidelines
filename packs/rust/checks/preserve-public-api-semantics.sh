#!/bin/sh
# Validator for craftsperson/rust/preserve-public-api-semantics.
#
# A project whose gates publish a library compares its public API with the last release.
#
# The check is in adherence/src/checks/public_api_kept.rs, and the invocation protocol in
# ../../../checks/README.md.

intent=craftsperson/rust/preserve-public-api-semantics
case $0 in */*) here=${0%/*} ;; *) here=. ;; esac
. "$here/adherence/run.sh"
