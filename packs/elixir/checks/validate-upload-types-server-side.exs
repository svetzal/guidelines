#!/usr/bin/env -S -u ERL_FLAGS -u ERL_AFLAGS -u ERL_ZFLAGS -u ERL_LIBS ELIXIR_ERL_OPTIONS=+fnu elixir
# Validator for craftsperson/elixir/phoenix/validate-upload-types-server-side.
#
# The type that a client gives a file decides nothing by itself.
#
# The check is in lib/upload_types.ex, and the invocation protocol in ../../../checks/README.md.

Code.require_file("lib/start.ex", __DIR__)

Adherence.Start.run(
  "craftsperson/elixir/phoenix/validate-upload-types-server-side",
  Adherence.UploadTypes,
  ~w(judgement upload_types)
)
