#!/usr/bin/env -S -u ERL_FLAGS -u ERL_AFLAGS -u ERL_ZFLAGS -u ERL_LIBS ELIXIR_ERL_OPTIONS=+fnu elixir
# Validator for craftsperson/elixir/phoenix/use-current-heex-component-apis.
#
# No template is written in the way of an older Phoenix.
#
# The check is in lib/old_templates.ex, and the invocation protocol in ../../../checks/README.md.

Code.require_file("lib/start.ex", __DIR__)

Adherence.Start.run(
  "craftsperson/elixir/phoenix/use-current-heex-component-apis",
  Adherence.OldTemplates,
  ~w(judgement layers old_templates templates)
)
