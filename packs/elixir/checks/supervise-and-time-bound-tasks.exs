#!/usr/bin/env -S -u ERL_FLAGS -u ERL_AFLAGS -u ERL_ZFLAGS -u ERL_LIBS ELIXIR_ERL_OPTIONS=+fnu elixir
# Validator for craftsperson/elixir/supervise-and-time-bound-tasks.
#
# Work started beside the caller is held by something, and every wait for it ends.
#
# The check is in lib/tasks.ex, and the invocation protocol in ../../../checks/README.md.

Code.require_file("lib/start.ex", __DIR__)

Adherence.Start.run(
  "craftsperson/elixir/supervise-and-time-bound-tasks",
  Adherence.Tasks,
  ~w(tasks assertion)
)
