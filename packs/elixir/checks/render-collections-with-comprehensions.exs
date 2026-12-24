#!/usr/bin/env -S -u ERL_FLAGS -u ERL_AFLAGS -u ERL_ZFLAGS -u ERL_LIBS ELIXIR_ERL_OPTIONS=+fnu elixir
# Validator for craftsperson/elixir/phoenix/render-collections-with-comprehensions.
#
# No template loops with a function that returns nothing to draw.
#
# The check is in lib/template_loops.ex, and the invocation protocol in ../../../checks/README.md.

Code.require_file("lib/start.ex", __DIR__)

Adherence.Start.run(
  "craftsperson/elixir/phoenix/render-collections-with-comprehensions",
  Adherence.TemplateLoops,
  ~w(judgement template_loops templates)
)
