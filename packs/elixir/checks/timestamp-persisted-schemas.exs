#!/usr/bin/env -S -u ERL_FLAGS -u ERL_AFLAGS -u ERL_ZFLAGS -u ERL_LIBS ELIXIR_ERL_OPTIONS=+fnu elixir
# Validator for craftsperson/elixir/phoenix/timestamp-persisted-schemas.
#
# Each schema of a table has `timestamps`.
#
# The check is in lib/timestamps.ex, and the invocation protocol in ../../../checks/README.md.

Code.require_file("lib/start.ex", __DIR__)

Adherence.Start.run(
  "craftsperson/elixir/phoenix/timestamp-persisted-schemas",
  Adherence.Timestamps,
  ~w(migrations timestamps)
)
