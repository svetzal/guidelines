defmodule Adherence.ScopedAccess do
  @moduledoc """
  Does the web layer hand on who is asking, or only the number of a user?

  `phx.gen.auth` gives each request a `current_scope`. A function that gets only
  `current_scope.user.id` cannot see an organization or a role that the scope has later.
  """

  @behaviour Adherence.Runner

  alias Adherence.{Judgement, Layers, Node, Repositories, SourceModule, Templates, Verdict}
  alias Adherence.{Workspace}

  @impl true
  def check(workspace, _config) do
    web = workspace |> Workspace.running_modules() |> Enum.filter(&Layers.web?/1)
    {templates, unread} = Templates.sorted(workspace)

    knows? =
      Enum.any?(web, fn module ->
        Enum.any?(module.code, fn {node, _} -> node.value in names(".") or named?(node) end)
      end)

    if knows?,
      do: judge(workspace, web, templates, unread),
      else:
        Verdict.not_applicable(%{knows_who_asks: false}, [
          "no code of the web layer knows a `current_scope` or a `current_user`"
        ])
  end

  defp names(dot), do: [dot <> "current_scope", dot <> "current_user"]
  defp named?(node), do: node.kind == :atom and node.value in names("")

  defp judge(workspace, web, templates, unread) do
    in_templates =
      for template <- templates,
          not declares?(template),
          {code, line} <- Templates.code(template),
          Node.any?(code, &match?(%Node{kind: :attribute, value: "current_user"}, &1)),
          uniq: true,
          do: %{where: "#{template.path}:#{line}"}

    data =
      Repositories.wanted(Repositories.names(workspace), Repositories.data_functions())

    # A function that only signs or names something needs no scope.
    bare =
      for module <- web,
          {%Node{kind: :call} = node, _around} <- module.code,
          Enum.any?(node.children, &bare_id?/1),
          called =
            Workspace.functions_called(workspace, module, SourceModule.full_name(module, node)),
          Enum.any?(called, fn {owner, function} ->
            not Layers.web?(owner) and function.body != nil and
              Repositories.reached?(workspace, owner, function.body, data)
          end),
          do: %{where: SourceModule.where(module, node), call: node.value}

    signals = %{
      templates: length(templates),
      templates_with_current_user: in_templates,
      calls_with_only_the_id_of_the_user: bare,
      templates_that_cannot_be_read: unread
    }

    Judgement.of(
      signals,
      [
        {in_templates,
         "place(s) in templates read `@current_user`, and not `@current_scope.user`"},
        {bare,
         "call(s) of the web layer give a function that asks the database the id of the user, and not the scope"}
      ],
      "no template reads `@current_user`, and no call that asks the database has only the id of the user who asks",
      "Only tests show that each query filters by the scope.",
      [Templates.unread_question(unread)]
    )
  end

  # `attr :current_user`: whoever uses the component gives it a user.
  defp declares?(%{module: nil}), do: false

  defp declares?(%{module: module}) do
    Enum.any?(module.code, fn {node, _around} ->
      match?(
        %Node{kind: :call, value: "attr", children: [%Node{value: "current_user"} | _]},
        node
      )
    end)
  end

  # `socket.assigns.current_scope.user.id`, `conn.assigns.current_user.id`, `scope.user.id`
  defp bare_id?(%Node{kind: :call, value: ".id", children: [holder]}) do
    case holder do
      %Node{value: value} when value in [".current_user", "current_user"] -> true
      %Node{kind: :call, value: ".user", children: [%Node{value: value}]} -> scope?(value)
      _other -> false
    end
  end

  defp bare_id?(%Node{}), do: false

  defp scope?(value), do: value in ~w(current_scope .current_scope scope)
end
