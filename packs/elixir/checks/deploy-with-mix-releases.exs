#!/usr/bin/env -S -u ERL_FLAGS -u ERL_AFLAGS -u ERL_ZFLAGS -u ERL_LIBS ELIXIR_ERL_OPTIONS=+fnu elixir
# Validator for craftsperson/elixir/deploy-with-mix-releases.
#
# The project does not depend on Distillery.
#
# The check is in lib/releases.ex, and the invocation protocol in ../../../checks/README.md.

Code.require_file("lib/start.ex", __DIR__)

Adherence.Start.run(
  "craftsperson/elixir/deploy-with-mix-releases",
  Adherence.Releases,
  ~w(comments mix_file releases)
)
