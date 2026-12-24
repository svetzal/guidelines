#!/usr/bin/env -S -u ERL_FLAGS -u ERL_AFLAGS -u ERL_ZFLAGS -u ERL_LIBS ELIXIR_ERL_OPTIONS=+fnu elixir
# Validator for craftsperson/elixir/phoenix/keep-ecto-queries-in-contexts.
#
# The web layer builds no database queries and does not call the repository.
#
# The check is in lib/web.ex, and the invocation protocol in ../../../checks/README.md.

Code.require_file("lib/start.ex", __DIR__)

Adherence.Start.run(
  "craftsperson/elixir/phoenix/keep-ecto-queries-in-contexts",
  Adherence.Web,
  ~w(layers repositories web)
)
