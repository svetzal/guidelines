#!/usr/bin/env -S -u ERL_FLAGS -u ERL_AFLAGS -u ERL_ZFLAGS -u ERL_LIBS ELIXIR_ERL_OPTIONS=+fnu elixir
# Validator for craftsperson/elixir/phoenix/let-fast-tests-use-the-sandboxed-database.
#
# No test replaces the repository.
#
# The check is in lib/repository_doubles.ex, and the invocation protocol in ../../../checks/README.md.

Code.require_file("lib/start.ex", __DIR__)

Adherence.Start.run(
  "craftsperson/elixir/phoenix/let-fast-tests-use-the-sandboxed-database",
  Adherence.RepositoryDoubles,
  ~w(judgement repositories repository_doubles)
)
