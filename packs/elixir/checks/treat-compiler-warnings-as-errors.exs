#!/usr/bin/env -S -u ERL_FLAGS -u ERL_AFLAGS -u ERL_ZFLAGS -u ERL_LIBS ELIXIR_ERL_OPTIONS=+fnu elixir
# Validator for craftsperson/elixir/treat-compiler-warnings-as-errors.
#
# A gate compiles the project and its tests, and fails on a warning.
#
# The check is in lib/compiler_warnings.ex, and the invocation protocol in ../../../checks/README.md.

Code.require_file("lib/start.ex", __DIR__)

Adherence.Start.run(
  "craftsperson/elixir/treat-compiler-warnings-as-errors",
  Adherence.CompilerWarnings,
  ~w(
    commands compiler_warnings effect gate_verdict gates mix_file paths repository shell
    workflows yaml
  )
)
