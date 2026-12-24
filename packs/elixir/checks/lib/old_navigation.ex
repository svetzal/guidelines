defmodule Adherence.OldNavigation do
  @moduledoc "Does a Phoenix project still use functions that Phoenix took out?"

  @behaviour Adherence.Runner

  alias Adherence.{Judgement, Layers, Names, Node, SourceModule, Templates, Verdict, Workspace}

  @old ~w(live_patch live_redirect push_redirect)
  @holders ["", "Phoenix.LiveView", "Phoenix.LiveView.Helpers"]

  @impl true
  def check(workspace, _config) do
    web = workspace |> Workspace.running_modules() |> Enum.filter(&Layers.web?/1)
    {templates, unread} = Templates.sorted(workspace)

    if web == [] do
      Verdict.not_applicable(%{web_modules: 0}, ["no module belongs to a web layer"])
    else
      in_code =
        for module <- web,
            {node, _around} <- module.code,
            old?(module, node),
            do: where(module, node)

      in_templates =
        for template <- templates,
            {code, _line} <- Templates.code(template),
            node <- Node.walk(code),
            old?(template.module, node),
            uniq: true,
            do: %{where: "#{template.path}:#{node.line}", call: node.value}

      views =
        for module <- Workspace.running_modules(workspace),
            {node, _around} <- module.code,
            view?(node),
            do: where(module, node)

      Judgement.of(
        %{
          web_modules: length(web),
          old_navigation: in_code ++ in_templates,
          phoenix_view: views,
          templates_that_cannot_be_read: unread
        },
        [
          {in_code ++ in_templates,
           "call(s) of `live_redirect`, `live_patch` or `push_redirect`, which `<.link>`, `push_navigate` and `push_patch` replace"},
          {views, "place(s) use `Phoenix.View`, which function components replace"}
        ],
        "no code and no template of the web layer uses `live_redirect`, `live_patch`, `push_redirect` or `Phoenix.View`",
        "Only tests show that each link goes where it should.",
        [Templates.unread_question(unread)]
      )
    end
  end

  defp where(module, node), do: %{where: SourceModule.where(module, node), call: node.value}

  # `live_redirect` of `Phoenix.LiveViewTest` is current, and only tests have it.
  defp old?(module, %Node{kind: kind, value: value}) when kind in [:call, :capture] do
    {holder, name} = Names.split(value)

    name in @old and holder in @holders and
      not (holder == "" and module != nil and SourceModule.defines?(module, name))
  end

  defp old?(_module, %Node{}), do: false

  defp view?(%Node{kind: kind, value: value}),
    do:
      (kind == :module and value == "Phoenix.View") or
        (kind == :call and String.starts_with?(value, "Phoenix.View."))
end
