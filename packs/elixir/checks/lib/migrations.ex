defmodule Adherence.Migrations do
  @moduledoc """
  What the migrations of a project do to its tables, in the order in which they run, as far
  as the code writes the names out.
  """

  alias Adherence.{Node, Place, SourceModule}

  @tables ~w(alter create create_if_not_exists)
  @columns ~w(add add_if_not_exists modify)
  @indexes ~w(index unique_index)

  @doc "The modules that are migrations, by the number in the name of their file."
  def modules(workspace) do
    workspace.modules
    |> Enum.filter(&(SourceModule.uses?(&1, ["Ecto.Migration"]) and not &1.file.test_code?))
    |> Enum.sort_by(&{Path.basename(&1.file.path), &1.file.path})
  end

  @doc """
  What the migrations do, one after the other:

    * `{:table, name, created?}` with `columns` in a block of `create table` or `alter table`
    * `{:column, table, name, node}` for each column of it, and `{:remove, table, name}`
    * `{:index, table, columns, name}`, `{:partial, table, columns}` for one of some rows,
      and `{:drop_index, name}`
    * `{:unique, table, columns, name, node}` next to one of these, for a unique index
    * `{:constraint, table, name}` for one that `create constraint` makes, and
      `{:unknown_constraint, node}` when the code works its name out
    * `{:drop, table}`, `{:rename_table, old, new}` and `{:rename, table, old, new}`
    * `{:unknown, node}` for a table or an index with a name that the code works out, and
      for SQL

  Each comes as `{module, what}`. What `down` does is left out.
  """
  def steps(workspace) do
    for module <- modules(workspace),
        {node, _around} = place <- module.code,
        not backwards?(place),
        what <- step(node),
        do: {module, what}
  end

  defp backwards?(place) do
    case Place.enclosing(place, SourceModule.definitions()) do
      %Node{children: [head | _]} -> head.value in ["down", "rollback"]
      nil -> false
    end
  end

  defp step(%Node{kind: :call, value: kind, children: [target | _]} = node)
       when kind in @tables do
    case target do
      %Node{kind: :call, value: "table", children: [name | options]} ->
        table(name(name), prefix(options), kind != "alter", node)

      %Node{kind: :call, value: value} = index when value in @indexes ->
        [index(index, :index) | unique(index)]

      %Node{kind: :call, value: "constraint", children: [table, name | _]} ->
        if name(table) && name(name),
          do: [{:constraint, name(table), name(name)}],
          else: [{:unknown_constraint, node}]

      _other ->
        []
    end
  end

  defp step(%Node{kind: :call, value: kind, children: [target | _]} = node)
       when kind in ~w(drop drop_if_exists) do
    case target do
      %Node{kind: :call, value: "table", children: [name | _]} ->
        if name(name), do: [{:drop, name(name)}], else: [{:unknown, node}]

      %Node{kind: :call, value: value} = index when value in @indexes ->
        [index(index, :drop_index)]

      _constraint ->
        []
    end
  end

  defp step(%Node{kind: :call, value: "rename", children: [table | rest]} = node) do
    to = Node.option(node, "to")

    case {table_name(table), rest, to && (table_name(to) || name(to))} do
      {old, [_to], new} when old != nil and new != nil ->
        [{:rename_table, old, new}]

      {table, [column, _to], new} when table != nil and new != nil ->
        [{:rename, table, name(column), new}]

      _worked_out ->
        [{:unknown, node}]
    end
  end

  defp step(%Node{kind: :call, value: value} = node) when value in ~w(execute execute_file),
    do: [{:unknown, node}]

  defp step(%Node{}), do: []

  defp table_name(%Node{kind: :call, value: "table", children: [name | _]}), do: name(name)
  defp table_name(%Node{}), do: nil

  # A table of another schema of the database is another table.
  defp prefix(options), do: Enum.any?(options, &List.keymember?(Node.keywords(&1), "prefix", 0))

  defp table(nil, _prefix?, _created?, node), do: [{:unknown, node}]

  defp table(name, prefix?, created?, node) do
    name = if prefix?, do: "a prefix, " <> name, else: name

    columns =
      Enum.flat_map(Node.walk(node), fn
        %Node{kind: :call, value: value, children: [column | _]} = add when value in @columns ->
          [if(name(column), do: {:column, name, name(column), add}, else: {:unknown, add})]

        %Node{kind: :call, value: value, children: [column | _]}
        when value in ~w(remove remove_if_exists) ->
          if name(column), do: [{:remove, name, name(column)}], else: []

        %Node{kind: :call, value: "timestamps"} = call ->
          [{:timestamps, name, call}]

        _other ->
          []
      end)

    [{:table, name, created?, node} | columns]
  end

  defp index(%Node{children: [table, columns | options]} = node, kind) do
    names = for column <- items(columns), do: name(column)
    name = name(table)
    whole? = not Enum.any?(options, &List.keymember?(Node.keywords(&1), "where", 0))

    cond do
      name == nil or hd(names ++ [nil]) == nil ->
        {:unknown, node}

      kind == :drop_index ->
        {kind, own_name(name, names, options)}

      whole? ->
        {kind, if(prefix(options), do: "a prefix, " <> name, else: name), names,
         own_name(name, names, options)}

      # An index of some of the rows does not serve every query for them.
      true ->
        {:partial, name, names}
    end
  end

  defp index(node, _kind), do: {:unknown, node}

  # A unique index of some of the rows counts too: a write can break it.
  defp unique(%Node{children: [table, columns | options]} = node) do
    names = for column <- items(columns), do: name(column)

    if name(table) != nil and nil not in names and
         (node.value == "unique_index" or option(options, "unique") == "true"),
       do: [{:unique, name(table), names, own_name(name(table), names, options), node}],
       else: []
  end

  defp unique(%Node{}), do: []

  defp option(options, name) do
    Enum.find_value(options, fn node ->
      case List.keyfind(Node.keywords(node), name, 0) do
        {^name, value} -> name(value)
        nil -> nil
      end
    end)
  end

  # Its name in the database, which Ecto makes of the table and the columns.
  defp own_name(table, columns, options) do
    option(options, "name") ||
      Enum.map_join([table | columns] ++ ["index"], "_", fn part ->
        part |> to_string() |> String.replace(~r/\W/, "_") |> String.trim_trailing("_")
      end)
  end

  @doc """
  For each migration that has SQL or works a name out, all the names in it, which can be
  those of an index or a constraint. `kinds` are the steps that count.
  """
  def texts(steps, kinds \\ [:unknown]) do
    modules =
      for {module, {kind, _node}} <- steps, kind in kinds, uniq: true, do: module

    for module <- modules do
      module.code
      |> Enum.flat_map(fn {node, _around} ->
        if node.kind in [:atom, :string, :sigil], do: [node.value || ""], else: []
      end)
      |> Enum.join("\n")
    end
  end

  defp items(%Node{kind: :list, children: items}), do: items
  defp items(node), do: [node]

  @doc "What an atom or a text names, or nil."
  def name(%Node{kind: kind, value: value}) when kind in [:atom, :string], do: value
  def name(%Node{}), do: nil
end
