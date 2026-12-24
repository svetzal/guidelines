#!/usr/bin/env -S -u ERL_FLAGS -u ERL_AFLAGS -u ERL_ZFLAGS -u ERL_LIBS ELIXIR_ERL_OPTIONS=+fnu elixir
# Validator for craftsperson/elixir/track-dependency-lifecycle-risk.
#
# Something asks Hex for retired packages.
#
# The check is in lib/dependency_lifecycle.ex, and the invocation protocol in ../../../checks/README.md.

Code.require_file("lib/start.ex", __DIR__)

Adherence.Start.run(
  "craftsperson/elixir/track-dependency-lifecycle-risk",
  Adherence.DependencyLifecycle,
  ~w(
    commands dependency_lifecycle documents effect gate_verdict gates mix_file paths repository
    shell workflows yaml
  )
)
