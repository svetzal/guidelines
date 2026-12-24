#!/bin/sh
# Validator for craftsperson/rust/centralize-workspace-dependencies.
#
# A dependency that several crates of a workspace need has its version in
# [workspace.dependencies] only.
#
# The check is in adherence/src/checks/shared_versions.rs, and the invocation protocol in
# ../../../checks/README.md.

intent=craftsperson/rust/centralize-workspace-dependencies
case $0 in */*) here=${0%/*} ;; *) here=. ;; esac
. "$here/adherence/run.sh"
