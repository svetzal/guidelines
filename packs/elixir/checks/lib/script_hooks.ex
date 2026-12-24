defmodule Adherence.ScriptHooks do
  @moduledoc """
  Is the JavaScript of a LiveView in hooks, and not in the template?

  The browser does not run a `<script>` that a patch of LiveView puts in the page.
  """

  @behaviour Adherence.Runner

  alias Adherence.{Judgement, SourceModule, Templates, TemplateScripts, Verdict, Workspace}

  @live ["Phoenix.LiveView", "Phoenix.LiveComponent"]

  @impl true
  def check(workspace, _config) do
    live = for module <- Workspace.running_modules(workspace), live?(module), do: module

    if live == [],
      do: Verdict.not_applicable(%{live_views: 0}, ["the project has no LiveView"]),
      else: judge(live, Templates.sorted(workspace))
  end

  defp live?(module), do: SourceModule.uses?(module, @live)

  defp judge(live, {templates, unread}) do
    beside = MapSet.new(live, fn module -> Path.rootname(module.file.path) end)

    raw =
      for script <- TemplateScripts.scripts(templates),
          not script.hook? and not TemplateScripts.page?(script.template),
          do: {kind(script.template, beside), %{where: script.where}}

    [inside, component, other] =
      for kind <- [:live, :component, :other], do: for({^kind, one} <- raw, do: one)

    Judgement.of(
      %{
        live_views: length(live),
        scripts_in_live_views: inside,
        scripts_in_components: component,
        scripts_in_other_templates: other,
        templates_that_cannot_be_read: unread
      },
      [{inside, "`<script>` tag(s) are in the template of a LiveView, and not in a hook"}],
      "no template of the #{length(live)} LiveView module(s) has a raw `<script>`",
      "Only a browser shows that a hook works after a patch.",
      [
        {component, "`<script>` tag(s) are in a component",
         "Look whether a LiveView uses it. Then its code belongs in a hook."},
        {other, "`<script>` tag(s) are in the page of a controller",
         "LiveView does not patch it. Look whether the code can go in `app.js`."},
        Templates.unread_question(unread)
      ]
    )
  end

  # `show.html.heex` belongs to the LiveView in `show.ex` beside it.
  defp kind(%{module: nil, path: path}, beside) do
    if String.replace_suffix(path, ".html.heex", "") in beside, do: :live, else: :other
  end

  defp kind(%{module: module}, _beside) do
    cond do
      live?(module) -> :live
      SourceModule.uses?(module, ["Phoenix.Component"]) -> :component
      true -> :other
    end
  end
end
