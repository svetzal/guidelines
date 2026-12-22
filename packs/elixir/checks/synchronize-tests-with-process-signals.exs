#!/usr/bin/env -S -u ERL_FLAGS -u ERL_AFLAGS -u ERL_ZFLAGS -u ERL_LIBS ELIXIR_ERL_OPTIONS=+fnu elixir
# Validator for craftsperson/elixir/synchronize-tests-with-process-signals.
#
# Tests wait for a signal from a process, not for a time and not by asking again and
# again whether it is alive.
#
# The check is in lib/waits.ex, and the invocation protocol in ../../../checks/README.md.

Code.require_file("lib/start.ex", __DIR__)

Adherence.Start.run(
  "craftsperson/elixir/synchronize-tests-with-process-signals",
  Adherence.Waits,
  ~w(waits tests)
)
