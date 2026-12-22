#!/bin/sh
# Validator for craftsperson/rust/compile-public-documentation.
#
# Every pub item in the library carries a doc comment, or is a module documented by its
# own //! header, so rustdoc has nothing undocumented to report.
#
# The check is in adherence/src/checks/public_docs.rs, and the invocation protocol in
# ../../../checks/README.md.

intent=craftsperson/rust/compile-public-documentation
case $0 in */*) here=${0%/*} ;; *) here=. ;; esac
. "$here/adherence/run.sh"
