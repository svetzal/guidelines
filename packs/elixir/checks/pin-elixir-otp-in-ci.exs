#!/usr/bin/env -S -u ERL_FLAGS -u ERL_AFLAGS -u ERL_ZFLAGS -u ERL_LIBS ELIXIR_ERL_OPTIONS=+fnu elixir
# Validator for craftsperson/elixir/pin-elixir-otp-in-ci.
#
# Each job that runs Mix names one release of Elixir and of OTP.
#
# The check is in lib/pinned_toolchain.ex, and the invocation protocol in ../../../checks/README.md.

Code.require_file("lib/start.ex", __DIR__)

Adherence.Start.run(
  "craftsperson/elixir/pin-elixir-otp-in-ci",
  Adherence.PinnedToolchain,
  ~w(
    commands effect gate_verdict gates mix_file paths pinned_toolchain repository shell
    toolchains workflows yaml
  )
)
