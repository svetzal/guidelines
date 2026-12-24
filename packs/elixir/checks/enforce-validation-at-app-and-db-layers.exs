#!/usr/bin/env -S -u ERL_FLAGS -u ERL_AFLAGS -u ERL_ZFLAGS -u ERL_LIBS ELIXIR_ERL_OPTIONS=+fnu elixir
# Validator for craftsperson/elixir/phoenix/enforce-validation-at-app-and-db-layers.
#
# A constraint that a changeset names is in the database, and the other way round.
#
# The check is in lib/constraints.ex, and the invocation protocol in ../../../checks/README.md.

Code.require_file("lib/start.ex", __DIR__)

Adherence.Start.run(
  "craftsperson/elixir/phoenix/enforce-validation-at-app-and-db-layers",
  Adherence.Constraints,
  ~w(constraints judgement migrations repositories schemas)
)
