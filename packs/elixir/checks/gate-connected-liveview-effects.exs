#!/usr/bin/env -S -u ERL_FLAGS -u ERL_AFLAGS -u ERL_ZFLAGS -u ERL_LIBS ELIXIR_ERL_OPTIONS=+fnu elixir
# Validator for craftsperson/elixir/phoenix/gate-connected-liveview-effects.
#
# A mount starts nothing before the socket is connected.
#
# The check is in lib/connected_effects.ex, and the invocation protocol in ../../../checks/README.md.

Code.require_file("lib/start.ex", __DIR__)

Adherence.Start.run(
  "craftsperson/elixir/phoenix/gate-connected-liveview-effects",
  Adherence.ConnectedEffects,
  ~w(connected_effects judgement)
)
