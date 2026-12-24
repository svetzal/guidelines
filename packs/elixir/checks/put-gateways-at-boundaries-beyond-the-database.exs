#!/usr/bin/env -S -u ERL_FLAGS -u ERL_AFLAGS -u ERL_ZFLAGS -u ERL_LIBS ELIXIR_ERL_OPTIONS=+fnu elixir
# Validator for craftsperson/elixir/phoenix/put-gateways-at-boundaries-beyond-the-database.
#
# Requests to other systems are sent by gateways.
#
# The check is in lib/outside_calls.ex, and the invocation protocol in ../../../checks/README.md.

Code.require_file("lib/start.ex", __DIR__)

Adherence.Start.run(
  "craftsperson/elixir/phoenix/put-gateways-at-boundaries-beyond-the-database",
  Adherence.OutsideCalls,
  ~w(judgement layers outside_calls repositories)
)
