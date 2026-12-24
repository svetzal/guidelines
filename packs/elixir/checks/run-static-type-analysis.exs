#!/usr/bin/env -S -u ERL_FLAGS -u ERL_AFLAGS -u ERL_ZFLAGS -u ERL_LIBS ELIXIR_ERL_OPTIONS=+fnu elixir
# Validator for craftsperson/elixir/run-static-type-analysis.
#
# A gate runs Dialyzer and fails on what it finds.
#
# The check is in lib/dialyzer_gate.ex, and the invocation protocol in ../../../checks/README.md.

Code.require_file("lib/start.ex", __DIR__)

Adherence.Start.run(
  "craftsperson/elixir/run-static-type-analysis",
  Adherence.DialyzerGate,
  ~w(
    commands dialyzer_gate effect gate_verdict gates mix_file paths repository shell workflows
    yaml
  )
)
