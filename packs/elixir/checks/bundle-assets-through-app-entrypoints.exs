#!/usr/bin/env -S -u ERL_FLAGS -u ERL_AFLAGS -u ERL_ZFLAGS -u ERL_LIBS ELIXIR_ERL_OPTIONS=+fnu elixir
# Validator for craftsperson/elixir/phoenix/bundle-assets-through-app-entrypoints.
#
# Pages load scripts and styles from the bundles of the project.
#
# The check is in lib/bundled_assets.ex, and the invocation protocol in ../../../checks/README.md.

Code.require_file("lib/start.ex", __DIR__)

Adherence.Start.run(
  "craftsperson/elixir/phoenix/bundle-assets-through-app-entrypoints",
  Adherence.BundledAssets,
  ~w(bundled_assets judgement template_scripts templates)
)
