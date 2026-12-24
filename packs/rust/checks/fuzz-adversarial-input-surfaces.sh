#!/bin/sh
# Validator for craftsperson/rust/fuzz-adversarial-input-surfaces.
#
# A gate runs the fuzz targets that the project has.
#
# The check is in adherence/src/checks/fuzzing.rs, and the invocation protocol in
# ../../../checks/README.md.

intent=craftsperson/rust/fuzz-adversarial-input-surfaces
case $0 in */*) here=${0%/*} ;; *) here=. ;; esac
. "$here/adherence/run.sh"
