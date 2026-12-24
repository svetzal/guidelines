#!/bin/sh
# Validator for craftsperson/rust/detect-undefined-behavior-with-miri.
#
# A gate runs the tests of unsafe code under Miri, unless native code is beside it or the
# project writes why not.
#
# The check is in adherence/src/checks/miri.rs, and the invocation protocol in
# ../../../checks/README.md.

intent=craftsperson/rust/detect-undefined-behavior-with-miri
case $0 in */*) here=${0%/*} ;; *) here=. ;; esac
. "$here/adherence/run.sh"
