defmodule Adherence.LiveSessions do
  @moduledoc """
  Do the routes of a Phoenix router share one `live_session` for each way to sign in?

  A plug of a pipeline runs for the first request. A move from one LiveView to another in
  the same `live_session` goes over the socket, and only `on_mount` runs then.
  """

  @behaviour Adherence.Runner

  alias Adherence.{Judgement, Node, SourceModule, Verdict, Workspace}

  # Plugs that turn away who has not signed in, by the names that people give them.
  @requires ~w(require_ ensure_ must_be_ check_ enforce_)
  @people ~w(auth user sign login logged admin member account)
  # The words for somebody who has no account, or who is on the way to one.
  @opposite ~w(not_auth unauth no_user guest sudo)

  @impl true
  def check(workspace, _config) do
    routers =
      for module <- workspace.modules,
          Workspace.running?(module) and SourceModule.uses?(module, ["Phoenix.Router"]),
          do: module

    live = for module <- routers, route <- routes(module), do: {module, route}
    sessions = for module <- routers, session <- sessions(module), do: {module, session}

    if live == [],
      do: Verdict.not_applicable(%{live_routes: 0}, ["no router has a route to a LiveView"]),
      else: judge(workspace, live, sessions)
  end

  defp judge(workspace, live, sessions) do
    twice = twice(sessions, & &1.name)
    alike = twice(for({_, %{hooks: [_ | _]}} = one <- sessions, do: one), &{&1.shape, &1.through})
    alike = alike -- twice
    apart = twice(for({_, %{hooks: [_ | _]}} = one <- sessions, do: one), & &1.shape)
    open = for {module, route} <- live, open?(workspace, module, route), do: route.finding

    signals = %{
      live_routes: length(live),
      live_sessions: length(sessions),
      live_sessions_with_one_name: twice,
      live_sessions_that_say_the_same: alike,
      routes_that_only_a_plug_protects: open
    }

    Judgement.of(
      signals,
      [
        {twice, "live_session(s) have the name of an earlier one"},
        {alike,
         "live_session(s) have the options and the pipelines of an earlier one, so their routes belong in that one"},
        {open,
         "route(s) to a LiveView go through a plug that asks people to sign in, and have no `on_mount` that asks again on the socket"}
      ],
      "each of the #{length(live)} route(s) to a LiveView that needs a person to sign in is in a live_session with an `on_mount`, and no two of the #{length(sessions)} live_session(s) say the same",
      "A check cannot tell whether a hook of `on_mount` asks for as much as the plug.",
      [
        {(apart -- alike) -- twice,
         "live_session(s) have the options of an earlier one behind other pipelines",
         "Look whether their routes can go in one."}
      ]
    )
  end

  # Those after the first with the same key, as findings.
  defp twice(sessions, key) do
    sessions
    |> Enum.group_by(fn {module, session} -> {module.file.path, key.(session)} end, &elem(&1, 1))
    |> Enum.flat_map(fn {_key, [_first | rest]} -> Enum.map(rest, & &1.finding) end)
    |> Enum.sort_by(& &1.where)
  end

  defp sessions(module) do
    for {%Node{kind: :call, value: "live_session", children: [name | options]} = node, around} <-
          module.code,
        options = Node.keywords(List.first(options) || name) do
      %{
        name: name.value,
        hooks: hooks(List.keyfind(options, "on_mount", 0)),
        shape: for({key, value} <- options, key != "do", do: {key, shape(value)}) |> Enum.sort(),
        through: plugs(module, node, around),
        finding: %{where: SourceModule.where(module, node), live_session: name.value}
      }
    end
  end

  defp hooks(nil), do: []
  defp hooks({"on_mount", %Node{kind: :list, children: hooks}}), do: hooks
  defp hooks({"on_mount", hook}), do: [hook]

  defp shape(%Node{} = node), do: {node.kind, node.value, Enum.map(node.children, &shape/1)}

  defp routes(module) do
    for {%Node{kind: :call, value: "live", children: [%Node{kind: :string} = path, view | _]} =
           node, around} <- module.code do
      %{
        view: view.value,
        prefixes: prefixes(around),
        session: Enum.find(around, &Node.call?(&1, ["live_session"])),
        through: plugs(module, node, around),
        finding: %{where: SourceModule.where(module, node), path: path.value}
      }
    end
  end

  # `ShopWeb` of the scopes around it, from the outside in.
  defp prefixes(around) do
    for %Node{kind: :call, value: "scope"} = scope <- Enum.reverse(around),
        %Node{kind: :module, value: name} <-
          Enum.take(scope.children, 2) ++ List.wrap(Node.option(scope, "alias")),
        do: name
  end

  # The names in the `pipe_through` of the scopes around it, before it.
  defp plugs(module, node, around) do
    scopes = for %Node{kind: :call, value: "scope", id: id} <- around, do: id

    for {%Node{kind: :call, value: "pipe_through", children: [names | _]} = through, outside} <-
          module.code,
        through.id < node.id,
        %Node{id: id} <- [Enum.find(outside, &Node.call?(&1, ["scope"]))],
        id in scopes,
        %Node{kind: :atom, value: name} <- Node.walk(names),
        do: name
  end

  # Is it behind a plug that turns people away, with nothing that does so on the socket?
  defp open?(workspace, module, route) do
    session_hooks = if route.session, do: hooks(option(route.session)), else: []

    Enum.any?(route.through, &requires?(module, &1)) and session_hooks == [] and
      not hooked?(workspace, route)
  end

  defp option(session) do
    case Node.option(session, "on_mount") do
      nil -> nil
      hooks -> {"on_mount", hooks}
    end
  end

  # A plug by its own name, or a pipeline that has one.
  defp requires?(module, name) do
    names =
      for {%Node{
             kind: :call,
             value: "pipeline",
             children: [%Node{kind: :atom, value: ^name} | _]
           } = node, _} <- module.code,
          %Node{kind: :call, value: "plug", children: [%Node{value: plug} | _]} <-
            Node.walk(node),
          is_binary(plug),
          do: plug

    Enum.any?([name | names], &turns_away?/1)
  end

  defp turns_away?(plug) do
    String.starts_with?(plug, @requires) and String.contains?(plug, @people) and
      not String.contains?(plug, @opposite)
  end

  # `on_mount` in the LiveView itself, or in what it uses. When the view is not a module of
  # the project, nothing is known of it.
  defp hooked?(workspace, route) do
    name = Enum.join(route.prefixes ++ [route.view], ".")
    view = workspace.by_name[name] || workspace.by_name[route.view]

    view == nil or on_mount?(view) or
      Enum.any?(view.used, fn used ->
        template = workspace.by_name[used]
        template != nil and on_mount?(template)
      end)
  end

  defp on_mount?(module) do
    Enum.any?(module.code, fn {node, _around} ->
      Node.call?(node, ~w(on_mount attach_hook)) or
        (node.kind == :call and node.value == "Phoenix.LiveView.on_mount")
    end)
  end
end
