#!/usr/bin/env -S -u ERL_FLAGS -u ERL_AFLAGS -u ERL_ZFLAGS -u ERL_LIBS ELIXIR_ERL_OPTIONS=+fnu elixir
# Validator for craftsperson/elixir/avoid-process-dictionary-state.
#
# The running system keeps nothing in the process dictionary.
#
# The check is in lib/process_state.ex, and the invocation protocol in ../../../checks/README.md.

Code.require_file("lib/start.ex", __DIR__)

Adherence.Start.run(
  "craftsperson/elixir/avoid-process-dictionary-state",
  Adherence.ProcessState,
  ~w(comments judgement process_state)
)
