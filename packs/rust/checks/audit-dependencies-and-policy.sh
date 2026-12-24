#!/bin/sh
# Validator for craftsperson/rust/audit-dependencies-and-policy.
#
# A gate runs cargo audit, and gates run cargo deny check on bans, licenses and
# sources. Each of them can stop a change, or runs on a timetable.
#
# The check is in adherence/src/checks/dependency_audit.rs, and the invocation protocol in
# ../../../checks/README.md.

intent=craftsperson/rust/audit-dependencies-and-policy
case $0 in */*) here=${0%/*} ;; *) here=. ;; esac
. "$here/adherence/run.sh"
