#!/usr/bin/env -S -u ERL_FLAGS -u ERL_AFLAGS -u ERL_ZFLAGS -u ERL_LIBS ELIXIR_ERL_OPTIONS=+fnu elixir
# Validator for craftsperson/elixir/phoenix/isolate-liveview-javascript-in-hooks.
#
# No LiveView has a raw script in its template.
#
# The check is in lib/script_hooks.ex, and the invocation protocol in ../../../checks/README.md.

Code.require_file("lib/start.ex", __DIR__)

Adherence.Start.run(
  "craftsperson/elixir/phoenix/isolate-liveview-javascript-in-hooks",
  Adherence.ScriptHooks,
  ~w(judgement script_hooks template_scripts templates)
)
