#!/usr/bin/env -S -u ERL_FLAGS -u ERL_AFLAGS -u ERL_ZFLAGS -u ERL_LIBS ELIXIR_ERL_OPTIONS=+fnu elixir
# Validator for craftsperson/elixir/isolate-batch-task-failures.
#
# No code waits for a failure that would end it first.
#
# The check is in lib/batch_failures.ex, and the invocation protocol in ../../../checks/README.md.

Code.require_file("lib/start.ex", __DIR__)

Adherence.Start.run(
  "craftsperson/elixir/isolate-batch-task-failures",
  Adherence.BatchFailures,
  ~w(batch_failures judgement)
)
