#!/usr/bin/env -S -u ERL_FLAGS -u ERL_AFLAGS -u ERL_ZFLAGS -u ERL_LIBS ELIXIR_ERL_OPTIONS=+fnu elixir
# Validator for craftsperson/elixir/keep-module-files-navigable.
#
# Each file has the name of a module in it.
#
# The check is in lib/module_files.ex, and the invocation protocol in ../../../checks/README.md.

Code.require_file("lib/start.ex", __DIR__)

Adherence.Start.run(
  "craftsperson/elixir/keep-module-files-navigable",
  Adherence.ModuleFiles,
  ~w(judgement module_files)
)
