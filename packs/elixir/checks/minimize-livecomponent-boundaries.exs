#!/usr/bin/env -S -u ERL_FLAGS -u ERL_AFLAGS -u ERL_ZFLAGS -u ERL_LIBS ELIXIR_ERL_OPTIONS=+fnu elixir
# Validator for craftsperson/elixir/phoenix/minimize-livecomponent-boundaries.
#
# Each LiveComponent does something that a function component cannot do.
#
# The check is in lib/live_components.ex, and the invocation protocol in ../../../checks/README.md.

Code.require_file("lib/start.ex", __DIR__)

Adherence.Start.run(
  "craftsperson/elixir/phoenix/minimize-livecomponent-boundaries",
  Adherence.LiveComponents,
  ~w(judgement live_components)
)
