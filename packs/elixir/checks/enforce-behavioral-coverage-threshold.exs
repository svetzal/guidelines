#!/usr/bin/env -S -u ERL_FLAGS -u ERL_AFLAGS -u ERL_ZFLAGS -u ERL_LIBS ELIXIR_ERL_OPTIONS=+fnu elixir
# Validator for craftsperson/elixir/enforce-behavioral-coverage-threshold.
#
# A gate measures the coverage of the tests, and fails below a threshold.
#
# The check is in lib/coverage.ex, and the invocation protocol in ../../../checks/README.md.

Code.require_file("lib/start.ex", __DIR__)

Adherence.Start.run(
  "craftsperson/elixir/enforce-behavioral-coverage-threshold",
  Adherence.Coverage,
  ~w(commands coverage effect gate_verdict gates mix_file paths repository shell workflows yaml)
)
