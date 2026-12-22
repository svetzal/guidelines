#!/usr/bin/env -S -u ERL_FLAGS -u ERL_AFLAGS -u ERL_ZFLAGS -u ERL_LIBS ELIXIR_ERL_OPTIONS=+fnu elixir
# Validator for craftsperson/elixir/prevent-unbounded-atom-creation.
#
# No text from outside the project becomes an atom.
#
# The check is in lib/atom_makers.ex, and the invocation protocol in ../../../checks/README.md.

Code.require_file("lib/start.ex", __DIR__)

Adherence.Start.run(
  "craftsperson/elixir/prevent-unbounded-atom-creation",
  Adherence.AtomMakers,
  ~w(atom_makers field_list origin origins sinks sources)
)
