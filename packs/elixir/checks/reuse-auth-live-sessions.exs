#!/usr/bin/env -S -u ERL_FLAGS -u ERL_AFLAGS -u ERL_ZFLAGS -u ERL_LIBS ELIXIR_ERL_OPTIONS=+fnu elixir
# Validator for craftsperson/elixir/phoenix/reuse-auth-live-sessions.
#
# Routes with the same way to sign in share one live_session.
#
# The check is in lib/live_sessions.ex, and the invocation protocol in ../../../checks/README.md.

Code.require_file("lib/start.ex", __DIR__)

Adherence.Start.run(
  "craftsperson/elixir/phoenix/reuse-auth-live-sessions",
  Adherence.LiveSessions,
  ~w(judgement live_sessions)
)
