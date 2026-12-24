#!/usr/bin/env -S -u ERL_FLAGS -u ERL_AFLAGS -u ERL_ZFLAGS -u ERL_LIBS ELIXIR_ERL_OPTIONS=+fnu elixir
# Validator for craftsperson/elixir/bound-concurrent-enumeration.
#
# Something limits the tasks that a collection starts.
#
# The check is in lib/task_batches.ex, and the invocation protocol in ../../../checks/README.md.

Code.require_file("lib/start.ex", __DIR__)

Adherence.Start.run(
  "craftsperson/elixir/bound-concurrent-enumeration",
  Adherence.TaskBatches,
  ~w(comments judgement task_batches)
)
