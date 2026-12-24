#!/usr/bin/env -S -u ERL_FLAGS -u ERL_AFLAGS -u ERL_ZFLAGS -u ERL_LIBS ELIXIR_ERL_OPTIONS=+fnu elixir
# Validator for craftsperson/elixir/keep-documentation-aligned.
#
# A gate builds the documentation and fails on a warning.
#
# The check is in lib/docs_gate.ex, and the invocation protocol in ../../../checks/README.md.

Code.require_file("lib/start.ex", __DIR__)

Adherence.Start.run(
  "craftsperson/elixir/keep-documentation-aligned",
  Adherence.DocsGate,
  ~w(commands docs_gate effect gate_verdict gates mix_file paths repository shell workflows yaml)
)
