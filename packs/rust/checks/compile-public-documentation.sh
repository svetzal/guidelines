#!/bin/sh
# Validator for craftsperson/rust/compile-public-documentation.
#
# A gate builds the documentation of the libraries, and a warning of rustdoc stops it.
#
# The check is in adherence/src/checks/public_docs.rs, and the invocation protocol in
# ../../../checks/README.md.

intent=craftsperson/rust/compile-public-documentation
case $0 in */*) here=${0%/*} ;; *) here=. ;; esac
. "$here/adherence/run.sh"
