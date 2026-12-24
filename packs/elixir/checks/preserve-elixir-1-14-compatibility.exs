#!/usr/bin/env -S -u ERL_FLAGS -u ERL_AFLAGS -u ERL_ZFLAGS -u ERL_LIBS ELIXIR_ERL_OPTIONS=+fnu elixir
# Validator for craftsperson/elixir/preserve-elixir-1-14-compatibility.
#
# CI builds and tests with the oldest Elixir that mix.exs accepts.
#
# The check is in lib/oldest_elixir.ex, and the invocation protocol in ../../../checks/README.md.

Code.require_file("lib/start.ex", __DIR__)

Adherence.Start.run(
  "craftsperson/elixir/preserve-elixir-1-14-compatibility",
  Adherence.OldestElixir,
  ~w(
    commands effect gate_verdict gates mix_file oldest_elixir paths repository shell toolchains
    workflows yaml
  )
)
