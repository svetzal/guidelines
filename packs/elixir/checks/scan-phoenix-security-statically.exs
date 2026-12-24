#!/usr/bin/env -S -u ERL_FLAGS -u ERL_AFLAGS -u ERL_ZFLAGS -u ERL_LIBS ELIXIR_ERL_OPTIONS=+fnu elixir
# Validator for craftsperson/elixir/phoenix/scan-phoenix-security-statically.
#
# A gate runs Sobelow and fails on what it finds.
#
# The check is in lib/sobelow_gate.ex, and the invocation protocol in ../../../checks/README.md.

Code.require_file("lib/start.ex", __DIR__)

Adherence.Start.run(
  "craftsperson/elixir/phoenix/scan-phoenix-security-statically",
  Adherence.SobelowGate,
  ~w(
    commands effect gate_verdict gates mix_file paths repository shell sobelow_gate workflows
    yaml
  )
)
