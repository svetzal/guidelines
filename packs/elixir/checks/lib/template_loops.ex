defmodule Adherence.TemplateLoops do
  @moduledoc "Does a template go through a collection with something that draws nothing?"

  @behaviour Adherence.Runner

  alias Adherence.{Judgement, Node, Templates, Verdict}

  @silent ~w(Enum.each Stream.each Stream.run)

  @impl true
  def check(workspace, _config) do
    {templates, unread} = Templates.sorted(workspace)

    if templates == [] and unread == [],
      do: Verdict.not_applicable(%{templates: 0}, ["the project has no HEEx template"]),
      else: judge(templates, unread)
  end

  defp judge(templates, unread) do
    silent =
      for template <- templates,
          {code, _line} <- Templates.code(template),
          node <- Node.walk(code),
          Node.call?(node, @silent),
          uniq: true,
          do: %{where: "#{template.path}:#{node.line}", call: node.value}

    Judgement.of(
      %{
        templates: length(templates),
        loops_that_draw_nothing: silent,
        templates_that_cannot_be_read: unread
      },
      [{silent, "loop(s) in templates give back `:ok` and draw nothing"}],
      "none of the #{length(templates)} template(s) read goes through a collection with `Enum.each`",
      "Only a test shows that each item is drawn once.",
      [Templates.unread_question(unread)]
    )
  end
end
