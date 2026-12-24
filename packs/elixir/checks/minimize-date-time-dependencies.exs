#!/usr/bin/env -S -u ERL_FLAGS -u ERL_AFLAGS -u ERL_ZFLAGS -u ERL_LIBS ELIXIR_ERL_OPTIONS=+fnu elixir
# Validator for craftsperson/elixir/minimize-date-time-dependencies.
#
# No package does what `Date`, `Time` and `DateTime` do.
#
# The check is in lib/date_packages.ex, and the invocation protocol in ../../../checks/README.md.

Code.require_file("lib/start.ex", __DIR__)

Adherence.Start.run(
  "craftsperson/elixir/minimize-date-time-dependencies",
  Adherence.DatePackages,
  ~w(comments date_packages documents mix_file)
)
