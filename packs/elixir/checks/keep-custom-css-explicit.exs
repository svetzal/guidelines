#!/usr/bin/env -S -u ERL_FLAGS -u ERL_AFLAGS -u ERL_ZFLAGS -u ERL_LIBS ELIXIR_ERL_OPTIONS=+fnu elixir
# Validator for craftsperson/elixir/phoenix/keep-custom-css-explicit.
#
# No style of the project uses `@apply`.
#
# The check is in lib/styles.ex, and the invocation protocol in ../../../checks/README.md.

Code.require_file("lib/start.ex", __DIR__)

Adherence.Start.run(
  "craftsperson/elixir/phoenix/keep-custom-css-explicit",
  Adherence.Styles,
  ~w(css styles)
)
