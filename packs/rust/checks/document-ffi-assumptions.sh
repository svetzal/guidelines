#!/bin/sh
# Validator for craftsperson/rust/document-ffi-assumptions.
#
# Each function with raw pointers at the border with another language has a text beside it.
#
# The check is in adherence/src/checks/ffi_docs.rs, and the invocation protocol in
# ../../../checks/README.md.

intent=craftsperson/rust/document-ffi-assumptions
case $0 in */*) here=${0%/*} ;; *) here=. ;; esac
. "$here/adherence/run.sh"
