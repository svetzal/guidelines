#!/usr/bin/env -S -u ERL_FLAGS -u ERL_AFLAGS -u ERL_ZFLAGS -u ERL_LIBS ELIXIR_ERL_OPTIONS=+fnu elixir
# Validator for craftsperson/elixir/phoenix/preserve-default-web-security-middleware.
#
# Each pipeline for browsers checks CSRF tokens and sets the secure headers.
#
# The check is in lib/browser_pipelines.ex, and the invocation protocol in ../../../checks/README.md.

Code.require_file("lib/start.ex", __DIR__)

Adherence.Start.run(
  "craftsperson/elixir/phoenix/preserve-default-web-security-middleware",
  Adherence.BrowserPipelines,
  ~w(browser_pipelines comments)
)
