#!/usr/bin/env -S -u ERL_FLAGS -u ERL_AFLAGS -u ERL_ZFLAGS -u ERL_LIBS ELIXIR_ERL_OPTIONS=+fnu elixir
# Validator for craftsperson/elixir/phoenix/preserve-tailwind-v4-source-discovery.
#
# Tailwind 4 finds the classes of the project by its `@source` directives.
#
# The check is in lib/tailwind_sources.ex, and the invocation protocol in ../../../checks/README.md.

Code.require_file("lib/start.ex", __DIR__)

Adherence.Start.run(
  "craftsperson/elixir/phoenix/preserve-tailwind-v4-source-discovery",
  Adherence.TailwindSources,
  ~w(css paths tailwind_sources)
)
