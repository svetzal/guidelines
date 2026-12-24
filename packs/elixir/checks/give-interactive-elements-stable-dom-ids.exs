#!/usr/bin/env -S -u ERL_FLAGS -u ERL_AFLAGS -u ERL_ZFLAGS -u ERL_LIBS ELIXIR_ERL_OPTIONS=+fnu elixir
# Validator for craftsperson/elixir/phoenix/give-interactive-elements-stable-dom-ids.
#
# Each form of a LiveView has an id, and no id is there two times.
#
# The check is in lib/template_ids.ex, and the invocation protocol in ../../../checks/README.md.

Code.require_file("lib/start.ex", __DIR__)

Adherence.Start.run(
  "craftsperson/elixir/phoenix/give-interactive-elements-stable-dom-ids",
  Adherence.TemplateIds,
  ~w(judgement template_ids templates)
)
