#!/usr/bin/env -S -u ERL_FLAGS -u ERL_AFLAGS -u ERL_ZFLAGS -u ERL_LIBS ELIXIR_ERL_OPTIONS=+fnu elixir
# Validator for craftsperson/test-observable-behavior.
#
# Every Elixir test asserts an outcome: it can fail when the behavior it runs is wrong.
#
# The check is in lib/outcomes.ex, and the invocation protocol in ../../../checks/README.md.

Code.require_file("lib/start.ex", __DIR__)

Adherence.Start.run(
  "craftsperson/test-observable-behavior",
  Adherence.Outcomes,
  ~w(outcomes assertion tests)
)
