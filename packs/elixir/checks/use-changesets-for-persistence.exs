#!/usr/bin/env -S -u ERL_FLAGS -u ERL_AFLAGS -u ERL_ZFLAGS -u ERL_LIBS ELIXIR_ERL_OPTIONS=+fnu elixir
# Validator for craftsperson/elixir/phoenix/use-changesets-for-persistence.
#
# No data from outside goes into the database without a changeset that casts it.
#
# The check is in lib/persisted.ex, and the invocation protocol in ../../../checks/README.md.

Code.require_file("lib/start.ex", __DIR__)

Adherence.Start.run(
  "craftsperson/elixir/phoenix/use-changesets-for-persistence",
  Adherence.Persisted,
  ~w(field_list judgement origin origins persisted repositories sources)
)
