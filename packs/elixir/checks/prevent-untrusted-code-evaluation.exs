#!/usr/bin/env -S -u ERL_FLAGS -u ERL_AFLAGS -u ERL_ZFLAGS -u ERL_LIBS ELIXIR_ERL_OPTIONS=+fnu elixir
# Validator for craftsperson/elixir/prevent-untrusted-code-evaluation.
#
# No text from outside the project is run as code.
#
# The check is in lib/evaluations.ex, and the invocation protocol in ../../../checks/README.md.

Code.require_file("lib/start.ex", __DIR__)

Adherence.Start.run(
  "craftsperson/elixir/prevent-untrusted-code-evaluation",
  Adherence.Evaluations,
  ~w(evaluations field_list origin origins sinks sources)
)
