#!/usr/bin/env -S -u ERL_FLAGS -u ERL_AFLAGS -u ERL_ZFLAGS -u ERL_LIBS ELIXIR_ERL_OPTIONS=+fnu elixir
# Validator for craftsperson/elixir/enforce-zero-credo-warnings.
#
# A gate runs `mix credo --strict` and fails on each finding.
#
# The check is in lib/credo_gate.ex, and the invocation protocol in ../../../checks/README.md.

Code.require_file("lib/start.ex", __DIR__)

Adherence.Start.run(
  "craftsperson/elixir/enforce-zero-credo-warnings",
  Adherence.CredoGate,
  ~w(
    commands comments credo_gate effect gate_verdict gates mix_file paths repository shell
    workflows yaml
  )
)
