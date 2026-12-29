#!/bin/sh
# Validator for craftsperson/rust/audit-dependencies-and-policy.
#
# The gates run cargo deny check on advisories, bans, licenses and sources. They can stop
# a change, or run on a timetable. The deny.toml that they use finds every unmaintained
# or unsound crate, and gives a reason for each advisory that it ignores.
#
# The check is in adherence/src/checks/dependency_audit.rs, and the invocation protocol in
# ../../../checks/README.md.

intent=craftsperson/rust/audit-dependencies-and-policy
case $0 in */*) here=${0%/*} ;; *) here=. ;; esac
. "$here/adherence/run.sh"
