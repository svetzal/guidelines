defmodule Adherence.Styles do
  @moduledoc "Do the project's own styles say what they do, without `@apply`?"

  @behaviour Adherence.Runner

  alias Adherence.{Css, Verdict}

  @impl true
  def check(workspace, _config) do
    sheets = Css.files(workspace.root)
    templates = Css.files(workspace.root, [".heex", ".eex"])

    if sheets == [],
      do:
        Verdict.not_applicable(%{style_sheets: 0}, ["the project has no style sheet of its own"]),
      else: judge(sheets, templates)
  end

  defp judge(sheets, templates) do
    found =
      for file <- sheets ++ templates, {place, _} <- Css.matches(file, ~r/@apply\s/), do: place

    signals = %{style_sheets: length(sheets), uses_of_apply: found}

    if found == [],
      do:
        Verdict.no_fault(
          signals,
          "none of the #{length(sheets)} style sheet(s) uses `@apply`",
          "A check cannot tell whether a rule of its own is easy to read, or needed next to the classes of Tailwind."
        ),
      else:
        Verdict.refuted(
          signals,
          ["#{length(found)} rule(s) put classes of Tailwind together with `@apply`"],
          found
        )
  end
end
