#!/usr/bin/env -S -u ERL_FLAGS -u ERL_AFLAGS -u ERL_ZFLAGS -u ERL_LIBS ELIXIR_ERL_OPTIONS=+fnu elixir
# Validator for craftsperson/elixir/start-test-processes-under-supervision.
#
# ExUnit owns the processes that tests start.
#
# The check is in lib/test_processes.ex, and the invocation protocol in ../../../checks/README.md.

Code.require_file("lib/start.ex", __DIR__)

Adherence.Start.run(
  "craftsperson/elixir/start-test-processes-under-supervision",
  Adherence.TestProcesses,
  ~w(judgement test_processes tests)
)
