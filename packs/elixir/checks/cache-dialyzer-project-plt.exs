#!/usr/bin/env -S -u ERL_FLAGS -u ERL_AFLAGS -u ERL_ZFLAGS -u ERL_LIBS ELIXIR_ERL_OPTIONS=+fnu elixir
# Validator for craftsperson/elixir/cache-dialyzer-project-plt.
#
# The CI that runs Dialyzer keeps the PLT of the project between runs.
#
# The check is in lib/plt_cache.ex, and the invocation protocol in ../../../checks/README.md.

Code.require_file("lib/start.ex", __DIR__)

Adherence.Start.run(
  "craftsperson/elixir/cache-dialyzer-project-plt",
  Adherence.PltCache,
  ~w(
    commands effect gate_verdict gates git_ignore mix_file paths plt_cache repository shell
    workflows yaml
  )
)
