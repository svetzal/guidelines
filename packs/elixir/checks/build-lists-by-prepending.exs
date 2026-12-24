#!/usr/bin/env -S -u ERL_FLAGS -u ERL_AFLAGS -u ERL_ZFLAGS -u ERL_LIBS ELIXIR_ERL_OPTIONS=+fnu elixir
# Validator for craftsperson/elixir/build-lists-by-prepending.
#
# No loop builds a list by adding at its end.
#
# The check is in lib/list_appends.ex, and the invocation protocol in ../../../checks/README.md.

Code.require_file("lib/start.ex", __DIR__)

Adherence.Start.run(
  "craftsperson/elixir/build-lists-by-prepending",
  Adherence.ListAppends,
  ~w(judgement list_appends)
)
