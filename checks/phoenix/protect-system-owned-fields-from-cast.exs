#!/usr/bin/env -S -u ERL_FLAGS -u ERL_AFLAGS -u ERL_ZFLAGS -u ERL_LIBS ELIXIR_ERL_OPTIONS=+fnu elixir
# Validator for craftsperson/elixir/phoenix/protect-system-owned-fields-from-cast.
#
# No changeset takes a field that the system owns from the parameters of a request.
#
# The check is in ../elixir/lib/casts.ex, and the invocation protocol in ../README.md.

Code.require_file("../elixir/lib/start.ex", __DIR__)

Adherence.Start.run(
  "craftsperson/elixir/phoenix/protect-system-owned-fields-from-cast",
  Adherence.Casts,
  ~w(casts field_list origin origins sources)
)
