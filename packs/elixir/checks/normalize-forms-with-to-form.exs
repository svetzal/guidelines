#!/usr/bin/env -S -u ERL_FLAGS -u ERL_AFLAGS -u ERL_ZFLAGS -u ERL_LIBS ELIXIR_ERL_OPTIONS=+fnu elixir
# Validator for craftsperson/elixir/phoenix/normalize-forms-with-to-form.
#
# No template reads a changeset.
#
# The check is in lib/template_forms.ex, and the invocation protocol in ../../../checks/README.md.

Code.require_file("lib/start.ex", __DIR__)

Adherence.Start.run(
  "craftsperson/elixir/phoenix/normalize-forms-with-to-form",
  Adherence.TemplateForms,
  ~w(judgement template_forms templates)
)
