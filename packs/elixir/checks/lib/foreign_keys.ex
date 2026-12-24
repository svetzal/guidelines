defmodule Adherence.ForeignKeys do
  @moduledoc """
  Has each foreign key that the migrations add an index that starts with it?

  PostgreSQL and SQLite make none by themselves. MySQL does.
  """

  @behaviour Adherence.Runner

  alias Adherence.{Migrations, Node, SourceModule, Verdict}

  @impl true
  def check(workspace, _config) do
    steps = Migrations.steps(workspace)
    keys = keys(steps)

    cond do
      keys == %{} ->
        Verdict.not_applicable(%{foreign_keys: 0}, ["no migration adds a foreign key"])

      mysql?(workspace) ->
        Verdict.not_applicable(%{foreign_keys: map_size(keys)}, [
          "the project uses MySQL, which makes an index for each foreign key"
        ])

      true ->
        judge(steps, keys)
    end
  end

  defp mysql?(workspace) do
    Enum.any?(workspace.modules, fn module ->
      Enum.any?(module.code, fn {node, _around} ->
        node.value == "Ecto.Adapters.MyXQL"
      end)
    end)
  end

  # `%{{table, column} => finding}` for those that are still there at the end.
  defp keys(steps) do
    Enum.reduce(steps, %{}, fn
      {module, {:column, table, column, node}}, keys ->
        if references?(node),
          do:
            Map.put_new(keys, {table, column}, %{
              where: SourceModule.where(module, node),
              column: "#{table}.#{column}"
            }),
          else: keys

      {_module, {:remove, table, column}}, keys ->
        Map.delete(keys, {table, column})

      {_module, {:drop, table}}, keys ->
        Map.reject(keys, fn {{owner, _column}, _finding} -> owner == table end)

      {_module, renamed}, keys when elem(renamed, 0) in [:rename, :rename_table] ->
        Map.new(keys, fn {{table, column}, finding} ->
          {table, [column]} = renamed(renamed, table, [column])
          {{table, column}, %{finding | column: "#{table}.#{column}"}}
        end)

      _step, keys ->
        keys
    end)
  end

  defp references?(%Node{children: [_name, type | _]}),
    do: Node.any?(type, &Node.call?(&1, ["references"]))

  defp references?(%Node{}), do: false

  defp judge(steps, keys) do
    indexed = indexed(steps)
    primary = primary(steps)
    partial = for {_module, {:partial, table, [first | _]}} <- steps, do: {table, first}
    texts = texts(steps)
    lacking = Enum.reject(keys, fn {key, _finding} -> key in indexed or key in primary end)

    {doubtful, bare} =
      Enum.split_with(lacking, fn {{table, column} = key, _finding} ->
        key in partial or Enum.any?(texts, &named?(&1, table, column))
      end)

    [doubtful, bare] =
      for group <- [doubtful, bare],
          do: group |> Enum.map(&elem(&1, 1)) |> Enum.sort_by(& &1.where)

    signals = %{
      foreign_keys: map_size(keys),
      without_an_index: bare,
      with_a_doubt: doubtful
    }

    if bare == [],
      do:
        Verdict.no_fault(
          signals,
          "each of the #{map_size(keys)} foreign key(s) that the migrations add has an index that starts with it, or leaves a doubt that is named here",
          "A check cannot tell which other fields the queries filter by, or whether the database uses an index.",
          [
            {doubtful,
             "foreign key(s) have an index for some rows, or one that the code works out",
             "Look whether a query for the key can use it."}
          ]
        ),
      else:
        Verdict.refuted(
          signals,
          ["#{length(bare)} foreign key(s) have no index that starts with them: #{names(bare)}"],
          bare
        )
  end

  defp names(found) do
    {shown, more} = Enum.split(found, 8)
    shown = Enum.map_join(shown, ", ", & &1.column)
    if more == [], do: shown, else: "#{shown} and #{length(more)} more"
  end

  defp renamed({:rename_table, table, new}, table, columns), do: {new, columns}

  defp renamed({:rename, table, old, new}, table, columns),
    do: {table, Enum.map(columns, &if(&1 == old, do: new, else: &1))}

  defp renamed(_other, table, columns), do: {table, columns}

  # An index that starts with the column finds the rows of the key.
  defp indexed(steps) do
    steps
    |> Enum.reduce([], fn
      {_module, {:index, table, [_ | _] = columns, name}}, found ->
        [{table, columns, name} | found]

      {_module, {:drop_index, name}}, found ->
        Enum.reject(found, &(elem(&1, 2) == name))

      {_module, {:drop, table}}, found ->
        Enum.reject(found, &(elem(&1, 0) == table))

      {_module, {:remove, table, column}}, found ->
        Enum.reject(found, fn {owner, columns, _name} ->
          owner == table and column in columns
        end)

      {_module, renamed}, found when elem(renamed, 0) in [:rename, :rename_table] ->
        Enum.map(found, fn {table, columns, name} ->
          {table, columns} = renamed(renamed, table, columns)
          {table, columns, name}
        end)

      _step, found ->
        found
    end)
    |> MapSet.new(fn {table, [first | _], _name} -> {table, first} end)
  end

  # The first column of a primary key, which has an index of its own.
  defp primary(steps) do
    steps
    |> Enum.flat_map(fn
      {_module, {:column, table, column, node}} ->
        if match?(%Node{value: "true"}, Node.option(node, "primary_key")),
          do: [{table, column}],
          else: []

      _step ->
        []
    end)
    |> Enum.uniq_by(&elem(&1, 0))
    |> MapSet.new()
  end

  # Where the code works a name out or is SQL, all the names around it, which can be those
  # of an index.
  defp texts(steps) do
    modules =
      for {module, {:unknown, _node}} <- steps, uniq: true, do: module

    for module <- modules do
      module.code
      |> Enum.flat_map(fn {node, _around} ->
        if node.kind in [:atom, :string, :sigil], do: [node.value || ""], else: []
      end)
      |> Enum.join("\n")
    end
  end

  defp named?(text, table, column) do
    text =~ ~r/\b#{Regex.escape(table)}\b/ and
      (text =~ ~r/\b#{Regex.escape(column)}\b/ or
         text =~ ~r/\bdrop\s+table\b[^;]*\b#{Regex.escape(table)}\b/i)
  end
end
