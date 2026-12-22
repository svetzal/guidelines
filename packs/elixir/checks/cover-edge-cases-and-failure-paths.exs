#!/usr/bin/env -S -u ERL_FLAGS -u ERL_AFLAGS -u ERL_ZFLAGS -u ERL_LIBS ELIXIR_ERL_OPTIONS=+fnu elixir
# Validator for craftsperson/cover-edge-cases-and-failure-paths.
#
# A test of a failure says which failure it expects, rather than accepting any.
#
# The check is in lib/failures.ex, and the invocation protocol in ../../../checks/README.md.

Code.require_file("lib/start.ex", __DIR__)

Adherence.Start.run(
  "craftsperson/cover-edge-cases-and-failure-paths",
  Adherence.Failures,
  ~w(failures tests)
)
