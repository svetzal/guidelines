#!/bin/sh
# Validator for craftsperson/rust/use-lockfiles-and-semver-ranges-by-artifact.
#
# A program has a Cargo.lock, and a published library asks for no exact version.
#
# The check is in adherence/src/checks/lock_file.rs, and the invocation protocol in
# ../../../checks/README.md.

intent=craftsperson/rust/use-lockfiles-and-semver-ranges-by-artifact
case $0 in */*) here=${0%/*} ;; *) here=. ;; esac
. "$here/adherence/run.sh"
