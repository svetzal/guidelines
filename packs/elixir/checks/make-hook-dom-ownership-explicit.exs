#!/usr/bin/env -S -u ERL_FLAGS -u ERL_AFLAGS -u ERL_ZFLAGS -u ERL_LIBS ELIXIR_ERL_OPTIONS=+fnu elixir
# Validator for craftsperson/elixir/phoenix/make-hook-dom-ownership-explicit.
#
# Each element with a hook has an id.
#
# The check is in lib/hook_elements.ex, and the invocation protocol in ../../../checks/README.md.

Code.require_file("lib/start.ex", __DIR__)

Adherence.Start.run(
  "craftsperson/elixir/phoenix/make-hook-dom-ownership-explicit",
  Adherence.HookElements,
  ~w(hook_elements judgement template_scripts templates)
)
