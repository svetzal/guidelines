#!/usr/bin/env -S -u ERL_FLAGS -u ERL_AFLAGS -u ERL_ZFLAGS -u ERL_LIBS ELIXIR_ERL_OPTIONS=+fnu elixir
# Validator for craftsperson/elixir/audit-dependency-vulnerabilities.
#
# A gate looks the locked dependencies up in a list of vulnerabilities.
#
# The check is in lib/dependency_audit.ex, and the invocation protocol in ../../../checks/README.md.

Code.require_file("lib/start.ex", __DIR__)

Adherence.Start.run(
  "craftsperson/elixir/audit-dependency-vulnerabilities",
  Adherence.DependencyAudit,
  ~w(
    commands dependency_audit effect gate_verdict gates mix_file paths repository shell
    workflows yaml
  )
)
