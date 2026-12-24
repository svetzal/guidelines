#!/usr/bin/env -S -u ERL_FLAGS -u ERL_AFLAGS -u ERL_ZFLAGS -u ERL_LIBS ELIXIR_ERL_OPTIONS=+fnu elixir
# Validator for craftsperson/elixir/phoenix/index-query-critical-fields.
#
# Each foreign key that a migration adds has an index.
#
# The check is in lib/foreign_keys.ex, and the invocation protocol in ../../../checks/README.md.

Code.require_file("lib/start.ex", __DIR__)

Adherence.Start.run(
  "craftsperson/elixir/phoenix/index-query-critical-fields",
  Adherence.ForeignKeys,
  ~w(foreign_keys migrations repositories)
)
