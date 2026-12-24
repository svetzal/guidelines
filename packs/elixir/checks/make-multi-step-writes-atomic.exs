#!/usr/bin/env -S -u ERL_FLAGS -u ERL_AFLAGS -u ERL_ZFLAGS -u ERL_LIBS ELIXIR_ERL_OPTIONS=+fnu elixir
# Validator for craftsperson/elixir/phoenix/make-multi-step-writes-atomic.
#
# A write that fails in a transaction takes the writes before it back.
#
# The check is in lib/atomic_writes.ex, and the invocation protocol in ../../../checks/README.md.

Code.require_file("lib/start.ex", __DIR__)

Adherence.Start.run(
  "craftsperson/elixir/phoenix/make-multi-step-writes-atomic",
  Adherence.AtomicWrites,
  ~w(atomic_writes judgement repositories)
)
