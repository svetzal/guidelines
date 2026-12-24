#!/bin/sh
# Validator for craftsperson/typescript/type-component-props-explicitly.
#
# Each component that takes props says what they are.
#
# The check is in lib/react.ts, and the invocation protocol in
# ../../../checks/README.md.

check=type-component-props-explicitly
case $0 in */*) here=${0%/*} ;; *) here=. ;; esac
. "$here/lib/run.sh"
