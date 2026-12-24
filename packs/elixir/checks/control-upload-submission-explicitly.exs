#!/usr/bin/env -S -u ERL_FLAGS -u ERL_AFLAGS -u ERL_ZFLAGS -u ERL_LIBS ELIXIR_ERL_OPTIONS=+fnu elixir
# Validator for craftsperson/elixir/phoenix/control-upload-submission-explicitly.
#
# Files are stored when a person submits the form.
#
# The check is in lib/upload_submission.ex, and the invocation protocol in ../../../checks/README.md.

Code.require_file("lib/start.ex", __DIR__)

Adherence.Start.run(
  "craftsperson/elixir/phoenix/control-upload-submission-explicitly",
  Adherence.UploadSubmission,
  ~w(judgement upload_submission)
)
