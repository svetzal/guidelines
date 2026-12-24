#!/usr/bin/env -S -u ERL_FLAGS -u ERL_AFLAGS -u ERL_ZFLAGS -u ERL_LIBS ELIXIR_ERL_OPTIONS=+fnu elixir
# Validator for craftsperson/elixir/pin-production-dependency-versions.
#
# Each dependency of the running system has a requirement with an upper end, and a lock file.
#
# The check is in lib/requirements.ex, and the invocation protocol in ../../../checks/README.md.

Code.require_file("lib/start.ex", __DIR__)

Adherence.Start.run(
  "craftsperson/elixir/pin-production-dependency-versions",
  Adherence.Requirements,
  ~w(
    commands effect gate_verdict gates git_ignore mix_file paths repository requirements shell
    workflows yaml
  )
)
