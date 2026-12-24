defmodule Adherence.Repositories do
  @moduledoc "The Ecto repositories of a workspace, and what the code asks of them."

  alias Adherence.{Names, Node, SourceModule, Workspace}

  @behind ~w(AshPostgres.Repo AshSqlite.Repo Ecto.Repo)

  # They write one record, and answer `{:ok, record}` or `{:error, changeset}`.
  @tagged ~w(delete insert insert_or_update update)
  @writes @tagged ++
            ~w(delete! delete_all insert! insert_all insert_or_update! update! update_all)

  # What a repository does with data. The rest, such as `config/0` or
  # `put_dynamic_repo/1`, sets it up.
  @data ~w(
    aggregate all all_by delete delete! delete_all exists? explain get get! get_by get_by!
    insert insert! insert_all insert_or_update insert_or_update! one one! preload query query!
    query_many query_many! reload reload! stream transact transaction update update!
    update_all
  )

  @doc "The functions that read or write data."
  def data_functions, do: @data

  @doc "The names of the modules that `use Ecto.Repo`."
  def names(workspace) do
    for(module <- workspace.modules, SourceModule.uses?(module, @behind), do: module.name)
    |> Enum.uniq()
    |> Enum.sort()
  end

  @doc "Does the project name this adapter, such as `Ecto.Adapters.MyXQL`?"
  def adapter?(workspace, name) do
    Enum.any?(workspace.modules, fn module ->
      Enum.any?(module.code, fn {node, _around} -> node.value == name end)
    end)
  end

  @doc "These functions of the repositories, to look for with `asked/3`."
  def wanted(repositories, functions),
    do:
      Names.wanted(for repository <- repositories, name <- functions, do: "#{repository}.#{name}")

  @doc "`insert!` when the node calls that function of a repository, or nil."
  def asked(module, %Node{} = node, wanted) do
    case SourceModule.find_name(module, node, wanted) do
      nil -> nil
      name -> name |> Names.split() |> elem(1)
    end
  end

  @doc "Does this code of a module ask a repository, itself or in a function of the project?"
  def reached?(workspace, module, code, wanted, depth \\ 3) do
    Enum.any?(Node.walk(code), fn node ->
      asked(module, node, wanted) != nil or
        (depth > 0 and node.kind in [:call, :capture] and
           workspace
           |> Workspace.functions_called(module, SourceModule.full_name(module, node))
           |> Enum.any?(fn {owner, function} ->
             function.body != nil and
               reached?(workspace, owner, function.body, wanted, depth - 1)
           end))
    end)
  end

  @doc "The functions that write."
  def writes, do: @writes

  @doc "Those that say in their answer whether they could."
  def tagged_writes, do: @tagged

  @doc "The places in the running system that call one of these functions, as `{module, place, name}`."
  def calls(workspace, functions) do
    wanted = workspace |> names() |> wanted(functions)

    for module <- Workspace.running_modules(workspace),
        {%Node{kind: :call} = node, _around} = place <- module.code,
        name = asked(module, node, wanted),
        do: {module, place, name}
  end
end
