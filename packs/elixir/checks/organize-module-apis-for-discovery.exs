#!/usr/bin/env -S -u ERL_FLAGS -u ERL_AFLAGS -u ERL_ZFLAGS -u ERL_LIBS ELIXIR_ERL_OPTIONS=+fnu elixir
# Validator for craftsperson/elixir/organize-module-apis-for-discovery.
#
# The public functions of a module come first.
#
# The check is in lib/module_order.ex, and the invocation protocol in ../../../checks/README.md.

Code.require_file("lib/start.ex", __DIR__)

Adherence.Start.run(
  "craftsperson/elixir/organize-module-apis-for-discovery",
  Adherence.ModuleOrder,
  ~w(judgement module_order)
)
