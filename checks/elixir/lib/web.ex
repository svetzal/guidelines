defmodule Adherence.Web do
  @moduledoc "Does the web layer of a Phoenix workspace leave the database to the contexts?"

  @behaviour Adherence.Runner

  alias Adherence.{Names, Node, SourceModule, Verdict, Workspace}

  @web_parts ~w(
    Phoenix.Channel Phoenix.Component Phoenix.Controller Phoenix.Endpoint
    Phoenix.LiveComponent Phoenix.LiveView Phoenix.Router Phoenix.Socket Phoenix.View
    Plug.Builder Plug.Router
  )

  @repositories ~w(AshPostgres.Repo AshSqlite.Repo Ecto.Repo)

  # What a repository does with data. The rest, such as `config/0` or
  # `put_dynamic_repo/1`, sets it up.
  @data_functions ~w(
    aggregate all all_by delete delete! delete_all exists? explain get get! get_by get_by!
    insert insert! insert_all insert_or_update insert_or_update! one one! preload query query!
    query_many query_many! reload reload! stream transact transaction update update!
    update_all
  )

  @sql_functions for name <- ~w(query query! query_many query_many! stream),
                     do: "Ecto.Adapters.SQL.#{name}"

  @query_functions Names.wanted(
                     for name <- ~w(
                           distinct dynamic except exclude first from group_by having intersect
                           join last limit lock offset or_having or_where order_by preload
                           reverse_order select select_merge subquery union union_all update
                           where windows with_cte
                         ),
                         do: "Ecto.Query.#{name}"
                   )

  @impl true
  def check(workspace, _config) do
    repositories = repositories(workspace)
    modules = workspace |> Workspace.running_modules() |> Enum.filter(&web?/1)
    signals = %{repositories: repositories, web_modules: length(modules)}

    cond do
      repositories == [] ->
        reason = "no module uses Ecto.Repo, so there is no database to ask"
        Verdict.not_applicable(signals, [reason])

      modules == [] ->
        Verdict.not_applicable(signals, ["no module belongs to a web layer"])

      true ->
        judge(signals, database_access(modules, repositories))
    end
  end

  defp judge(signals, access) do
    calls = for {:repository_call, found} <- access, do: found
    queries = for {:query, found} <- access, do: found

    signals =
      Map.merge(signals, %{
        repository_calls_in_web_layer: calls,
        queries_built_in_web_layer: queries
      })

    faults = [
      {calls, "call(s) in the web layer go to the repository directly"},
      {queries, "expression(s) in the web layer build a database query"}
    ]

    case for {[_ | _] = found, fault} <- faults, do: "#{length(found)} #{fault}" do
      [] ->
        Verdict.no_fault(
          signals,
          "none of the #{signals.web_modules} module(s) of the web layer builds a query or " <>
            "calls the repository",
          "A check cannot tell whether the contexts hold the rules on who may read what, or " <>
            "whether their tests cover them."
        )

      evidence ->
        Verdict.refuted(signals, evidence, calls ++ queries)
    end
  end

  # The names of the modules that `use Ecto.Repo`.
  defp repositories(workspace) do
    for(module <- workspace.modules, SourceModule.uses?(module, @repositories), do: module.name)
    |> Enum.uniq()
    |> Enum.sort()
  end

  # Does it answer requests or draw pages? One of these says so: what the module uses,
  # itself or through the project's own `use ShopWeb, :live_view`, that it is a plug, or
  # that it lives under `ShopWeb`.
  defp web?(module) do
    SourceModule.uses?(module, @web_parts) or plug?(module) or in_web_namespace?(module.name)
  end

  defp plug?(module) do
    Enum.any?(module.code, fn {node, _around} ->
      match?(%Node{kind: :define, value: "behaviour", children: [%Node{value: "Plug"}]}, node)
    end)
  end

  defp in_web_namespace?(name) do
    namespace = Names.root(name) || name
    namespace != "Web" and String.ends_with?(namespace, "Web")
  end

  # `{:repository_call | :query, finding}` for each way to the database.
  defp database_access(modules, repositories) do
    data = for repository <- repositories, name <- @data_functions, do: "#{repository}.#{name}"
    wanted = Names.wanted(data ++ @sql_functions)

    for module <- modules,
        place <- module.code,
        {kind, call} <- access(module, place, wanted),
        {node, _around} = place,
        do: {kind, %{where: SourceModule.where(module, node), call: call}}
  end

  defp access(module, {node, _around} = place, wanted) do
    name = SourceModule.find_name(module, node, wanted)

    cond do
      name != nil and not probe?(node, name) -> [repository_call: name]
      query?(module, node) and not part_of_query?(module, place) -> [query: node.value]
      true -> []
    end
  end

  # `SELECT 1` asks whether the database answers, and reads no data.
  defp probe?(%Node{children: arguments}, name) do
    position = if name in @sql_functions, do: 1, else: 0

    case Enum.at(arguments, position) do
      %Node{kind: :string, value: text} -> text =~ ~r/\A\s*select\s+1\s*;?\s*\z/i
      _no_text -> false
    end
  end

  # Is it a step of a query that another call in the same expression finishes?
  defp part_of_query?(module, {_node, around}),
    do: Enum.any?(around, &(&1.kind == :call and query?(module, &1)))

  defp query?(module, node), do: SourceModule.find_name(module, node, @query_functions) != nil
end
