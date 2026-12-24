#!/usr/bin/env -S -u ERL_FLAGS -u ERL_AFLAGS -u ERL_ZFLAGS -u ERL_LIBS ELIXIR_ERL_OPTIONS=+fnu elixir
# Validator for craftsperson/elixir/require-clean-formatting.
#
# A gate runs `mix format --check-formatted` on the whole project, and fails when it does.
#
# The check is in lib/formatting.ex, and the invocation protocol in ../../../checks/README.md.

Code.require_file("lib/start.ex", __DIR__)

Adherence.Start.run(
  "craftsperson/elixir/require-clean-formatting",
  Adherence.Formatting,
  ~w(commands effect formatting gate_verdict gates mix_file paths repository shell workflows yaml)
)
