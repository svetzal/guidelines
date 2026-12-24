#!/usr/bin/env -S -u ERL_FLAGS -u ERL_AFLAGS -u ERL_ZFLAGS -u ERL_LIBS ELIXIR_ERL_OPTIONS=+fnu elixir
# Validator for craftsperson/elixir/phoenix/preserve-stream-dom-contract.
#
# Each stream has a container and an id for each item.
#
# The check is in lib/template_streams.ex, and the invocation protocol in ../../../checks/README.md.

Code.require_file("lib/start.ex", __DIR__)

Adherence.Start.run(
  "craftsperson/elixir/phoenix/preserve-stream-dom-contract",
  Adherence.TemplateStreams,
  ~w(judgement template_streams templates)
)
