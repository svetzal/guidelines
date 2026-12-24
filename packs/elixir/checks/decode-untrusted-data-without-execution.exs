#!/usr/bin/env -S -u ERL_FLAGS -u ERL_AFLAGS -u ERL_ZFLAGS -u ERL_LIBS ELIXIR_ERL_OPTIONS=+fnu elixir
# Validator for craftsperson/elixir/decode-untrusted-data-without-execution.
#
# No text from outside is decoded as Erlang terms.
#
# The check is in lib/term_decoders.ex, and the invocation protocol in ../../../checks/README.md.

Code.require_file("lib/start.ex", __DIR__)

Adherence.Start.run(
  "craftsperson/elixir/decode-untrusted-data-without-execution",
  Adherence.TermDecoders,
  ~w(field_list origin origins sinks sources term_decoders)
)
