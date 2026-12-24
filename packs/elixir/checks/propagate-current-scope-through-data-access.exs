#!/usr/bin/env -S -u ERL_FLAGS -u ERL_AFLAGS -u ERL_ZFLAGS -u ERL_LIBS ELIXIR_ERL_OPTIONS=+fnu elixir
# Validator for craftsperson/elixir/phoenix/propagate-current-scope-through-data-access.
#
# Pages read the scope, and give it to the core.
#
# The check is in lib/scoped_access.ex, and the invocation protocol in ../../../checks/README.md.

Code.require_file("lib/start.ex", __DIR__)

Adherence.Start.run(
  "craftsperson/elixir/phoenix/propagate-current-scope-through-data-access",
  Adherence.ScopedAccess,
  ~w(judgement layers repositories scoped_access templates)
)
