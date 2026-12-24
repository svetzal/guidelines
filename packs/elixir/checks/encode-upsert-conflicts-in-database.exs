#!/usr/bin/env -S -u ERL_FLAGS -u ERL_AFLAGS -u ERL_ZFLAGS -u ERL_LIBS ELIXIR_ERL_OPTIONS=+fnu elixir
# Validator for craftsperson/elixir/phoenix/encode-upsert-conflicts-in-database.
#
# A record is not looked up first to decide whether to insert it.
#
# The check is in lib/upserts.ex, and the invocation protocol in ../../../checks/README.md.

Code.require_file("lib/start.ex", __DIR__)

Adherence.Start.run(
  "craftsperson/elixir/phoenix/encode-upsert-conflicts-in-database",
  Adherence.Upserts,
  ~w(judgement migrations repositories schemas upserts)
)
