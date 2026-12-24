#!/usr/bin/env -S -u ERL_FLAGS -u ERL_AFLAGS -u ERL_ZFLAGS -u ERL_LIBS ELIXIR_ERL_OPTIONS=+fnu elixir
# Validator for craftsperson/elixir/phoenix/preserve-inward-web-dependency-direction.
#
# The core names no module of the web layer.
#
# The check is in lib/inward.ex, and the invocation protocol in ../../../checks/README.md.

Code.require_file("lib/start.ex", __DIR__)

Adherence.Start.run(
  "craftsperson/elixir/phoenix/preserve-inward-web-dependency-direction",
  Adherence.Inward,
  ~w(inward judgement layers)
)
