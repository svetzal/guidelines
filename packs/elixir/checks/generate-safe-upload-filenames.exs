#!/usr/bin/env -S -u ERL_FLAGS -u ERL_AFLAGS -u ERL_ZFLAGS -u ERL_LIBS ELIXIR_ERL_OPTIONS=+fnu elixir
# Validator for craftsperson/elixir/phoenix/generate-safe-upload-filenames.
#
# No file is stored under the name that a client gave it.
#
# The check is in lib/upload_names.ex, and the invocation protocol in ../../../checks/README.md.

Code.require_file("lib/start.ex", __DIR__)

Adherence.Start.run(
  "craftsperson/elixir/phoenix/generate-safe-upload-filenames",
  Adherence.UploadNames,
  ~w(upload_names)
)
