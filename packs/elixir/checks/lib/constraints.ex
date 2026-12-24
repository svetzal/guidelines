defmodule Adherence.Constraints do
  @moduledoc """
  Do the changesets and the database agree on the constraints?

  `unique_constraint/3` and its like only translate an error of the database. Without a
  constraint of that name there, they do nothing. `unsafe_validate_unique/4` only asks
  first, so two writes at the same time both pass.
  """

  @behaviour Adherence.Runner

  alias Adherence.{Judgement, Migrations, Names, Node, Repositories, Schemas, SourceModule}
  alias Adherence.{Verdict, Workspace}

  @translators Names.wanted(~w(
                 Ecto.Changeset.assoc_constraint Ecto.Changeset.check_constraint
                 Ecto.Changeset.exclusion_constraint Ecto.Changeset.foreign_key_constraint
                 Ecto.Changeset.unique_constraint
               ))
  @asks_first Names.wanted(~w(Ecto.Changeset.unsafe_validate_unique))

  # PostgreSQL cuts longer names off.
  @longest_name 63

  @impl true
  def check(workspace, _config) do
    schemas = Schemas.all(workspace)
    steps = Migrations.steps(workspace)
    made = for {_module, {:table, table, true, _node}} <- steps, into: MapSet.new(), do: table

    own =
      for {_name, schema} <- schemas,
          schema.table in made and not schema.renamed?,
          do: schema

    said = for schema <- own, one <- said(schema), do: one
    unique = unique(steps)

    if own == [] do
      Verdict.not_applicable(%{schemas_of_tables_made_here: 0}, [
        "no schema is of a table that a migration here makes"
      ])
    else
      judge(workspace, own, said, database(workspace, steps, unique), unique)
    end
  end

  defp judge(workspace, own, said, database, unique) do
    {lacking, doubtful} =
      said
      |> Enum.filter(&(&1.kind != :asks_first and lacks?(&1, database)))
      |> Enum.split_with(&sure?(&1, database))

    alone =
      for %{kind: :asks_first} = one <- said,
          not Enum.any?(said, &(&1.kind == :unique and &1.table == one.table and same?(&1, one))),
          do: one

    untranslated = untranslated(workspace, own, said, unique)

    signals = %{
      schemas_of_tables_made_here: length(own),
      constraints_that_the_database_lacks: places(lacking),
      constraints_that_a_check_cannot_find: places(doubtful),
      uniqueness_that_is_only_asked_for: places(alone),
      unique_indexes_that_no_changeset_names: untranslated
    }

    Judgement.of(
      signals,
      [
        {signals.constraints_that_the_database_lacks,
         "constraint(s) in a changeset have no counterpart in the migrations, so they never turn an error into a message"},
        {signals.uniqueness_that_is_only_asked_for,
         "call(s) of `unsafe_validate_unique` have no `unique_constraint` for the same fields, so two writes at the same time both pass"}
      ],
      "each constraint that the changesets of #{length(own)} schema(s) name is in the migrations, or leaves a doubt that is named here",
      "A check cannot tell which other rules of the project the database should keep.",
      [
        {signals.constraints_that_a_check_cannot_find,
         "constraint(s) in a changeset are not visible in the migrations, which have SQL or names that the code works out",
         "Look whether the database has a constraint of that name."},
        {untranslated,
         "unique index(es) have no `unique_constraint` in the code, so a second record raises an exception",
         "Decide whether a person can cause that, and should get a message."}
      ]
    )
  end

  defp places(found), do: Enum.map(found, &Map.take(&1, [:where, :constraint]))

  # ---- What the changesets say ---------------------------------------------

  defp said(%{module: module} = schema) do
    for {%Node{kind: :call} = node, _around} <- module.code,
        name = name_of(module, node),
        one <- List.wrap(constraint(name, node, schema)),
        do: Map.merge(one, %{where: SourceModule.where(module, node), table: schema.table})
  end

  defp name_of(module, node) do
    case SourceModule.find_name(module, node, @translators) ||
           SourceModule.find_name(module, node, @asks_first) do
      nil -> nil
      name -> Names.base(name)
    end
  end

  defp constraint("unsafe_validate_unique", %Node{children: [_changeset, fields | _]}, _schema) do
    case names(fields) do
      nil -> nil
      fields -> %{kind: :asks_first, fields: fields, constraint: "unique " <> inspect(fields)}
    end
  end

  defp constraint("unique_constraint", %Node{children: [_, fields | _]} = node, schema) do
    case names(fields) do
      nil ->
        nil

      fields ->
        default = Enum.join([schema.table | fields] ++ ["index"], "_")
        named(node, default, %{kind: :unique, fields: fields})
    end
  end

  defp constraint("foreign_key_constraint", %Node{children: [_, field | _]} = node, schema) do
    if Migrations.name(field),
      do: named(node, "#{schema.table}_#{field.value}_fkey", %{kind: :foreign_key})
  end

  defp constraint("assoc_constraint", %Node{children: [_, field | _]} = node, schema) do
    case schema.keys[field.value] do
      nil -> nil
      key -> named(node, "#{schema.table}_#{key}_fkey", %{kind: :foreign_key})
    end
  end

  defp constraint(_check_or_exclusion, node, _schema), do: named(node, nil, %{kind: :rule})

  defp named(node, default, constraint) do
    given = Node.option(node, "name")

    cond do
      # `match: :suffix` stands for more than one name.
      Node.option?(node, "match") -> nil
      given != nil and Migrations.name(given) == nil -> nil
      given == nil and default == nil -> nil
      true -> Map.put(constraint, :constraint, (given && given.value) || default)
    end
  end

  defp names(%Node{kind: :atom, value: name}), do: [name]

  defp names(%Node{kind: :list, children: [_ | _] = items}),
    do: if(Enum.all?(items, &(&1.kind == :atom)), do: Enum.map(items, & &1.value))

  defp names(%Node{}), do: nil

  defp same?(one, other), do: Enum.sort(one.fields) == Enum.sort(other.fields)

  # ---- What the database has -----------------------------------------------

  # `%{name => {table, columns, where}}` of the unique indexes at the end.
  defp unique(steps) do
    Enum.reduce(steps, %{}, fn
      {module, {:unique, table, columns, name, node}}, found ->
        Map.put(found, name, {table, columns, SourceModule.where(module, node)})

      {_module, {:drop_index, name}}, found ->
        Map.delete(found, name)

      {_module, {:drop, table}}, found ->
        Map.reject(found, fn {_name, {owner, _columns, _where}} -> owner == table end)

      _step, found ->
        found
    end)
  end

  # A name that was there once can still be there: what drops a constraint is not always
  # plain. So nothing but an index is taken away.
  defp database(workspace, steps, unique) do
    keys =
      for {_module, {:column, table, column, node}} <- steps,
          reference = Enum.find(Node.walk(node), &Node.call?(&1, ["references"])),
          do: key_name(reference) || "#{table}_#{column}_fkey"

    rules = for {_module, {:constraint, _table, name}} <- steps, do: name
    primary = for {_module, {:table, table, true, _node}} <- steps, do: "#{table}_pkey"

    %{
      names: MapSet.new(Map.keys(unique) ++ keys ++ rules ++ primary),
      # SQLite does not say which foreign key a write breaks.
      sqlite?: Repositories.adapter?(workspace, "Ecto.Adapters.SQLite3"),
      # A table with another name keeps the names of its constraints.
      renamed: for({_module, {:rename_table, old, new}} <- steps, name <- [old, new], do: name),
      texts: Migrations.texts(steps, [:unknown, :unknown_constraint])
    }
  end

  defp key_name(reference) do
    case Node.option(reference, "name") do
      nil -> nil
      # A name that the code works out stands for none.
      node -> Migrations.name(node) || ""
    end
  end

  defp lacks?(%{constraint: name} = one, database) do
    name not in database.names and String.length(name) < @longest_name and
      not (one.kind == :foreign_key and database.sqlite?)
  end

  defp sure?(%{table: table} = one, database) do
    table not in database.renamed and
      not Enum.any?(database.texts, fn text ->
        text =~ ~r/\b#{Regex.escape(table)}\b/ or String.contains?(text, one.constraint)
      end)
  end

  # ---- The other way around ------------------------------------------------

  defp untranslated(workspace, own, said, unique) do
    tables = for schema <- own, do: schema.table
    translated = for %{constraint: name} <- said, do: name

    # A name in any other place, such as a list of constraints, counts too, and an upsert
    # has no error to translate.
    words =
      for module <- workspace.modules,
          Workspace.running?(module),
          {%Node{kind: kind, value: value}, _around} <- module.code,
          kind in [:atom, :string],
          into: MapSet.new(),
          do: value

    upserted =
      for {_module, {node, _around}, _name} <-
            Repositories.calls(workspace, Repositories.writes()),
          target = Node.option(node, "conflict_target"),
          do: target |> List.wrap() |> Enum.flat_map(&Node.walk/1) |> column_names()

    for {name, {table, columns, where}} <- Enum.sort_by(unique, &elem(&1, 0)),
        table in tables,
        name not in translated and name not in words,
        Enum.sort(columns) not in upserted,
        do: %{where: where, constraint: name}
  end

  defp column_names(nodes),
    do: for(%Node{kind: :atom, value: name} <- nodes, do: name) |> Enum.sort()
end
