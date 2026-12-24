defmodule Adherence.Timestamps do
  @moduledoc "Does each schema of a table of the project say when a record was made and changed?"

  @behaviour Adherence.Runner

  alias Adherence.{Migrations, Node, SourceModule, Verdict, Workspace}

  # What a block of `schema` can have. Any other call in it can add fields.
  @known ~w(
    belongs_to embeds_many embeds_one field has_many has_one many_to_many timestamps
  )

  @impl true
  def check(workspace, _config) do
    schemas =
      for module <- workspace.modules,
          Workspace.running?(module),
          {%Node{kind: :call, value: "schema", children: [table | _]} = node, _around} <-
            module.code,
          Node.option?(node, "do") or List.last(node.children).kind == :list,
          SourceModule.uses?(module, ["Ecto.Schema"]),
          do: {module, node, Migrations.name(table)}

    if schemas == [],
      do: Verdict.not_applicable(%{schemas: 0}, ["no module has an Ecto schema of a table"]),
      else: judge(workspace, schemas)
  end

  defp judge(workspace, schemas) do
    made = for {_module, {:table, name, true, _node}} <- Migrations.steps(workspace), do: name

    found =
      for {module, node, table} <- schemas do
        finding = %{where: SourceModule.where(module, node), table: table}
        {sort(node, table in made), finding}
      end

    [without, partly, elsewhere, unknown] =
      for kind <- [:without, :partly, :elsewhere, :unknown],
          do: for({^kind, finding} <- found, do: finding)

    signals = %{
      schemas: length(schemas),
      without_timestamps: without,
      with_one_of_the_two: partly,
      without_timestamps_for_a_table_of_unknown_origin: elsewhere,
      with_a_macro_that_the_check_does_not_know: unknown
    }

    if without == [],
      do:
        Verdict.no_fault(
          signals,
          "each of the #{length(schemas)} schema(s) has timestamps, or leaves a doubt that is named here",
          "A check cannot tell whether every write goes through Ecto, which fills them in.",
          [
            {partly, "schema(s) have only one of `inserted_at` and `updated_at`",
             "Decide whether such a record never changes."},
            {elsewhere, "schema(s) have none, for a table that no migration here makes",
             "Look whether the project owns the table."},
            {unknown, "schema(s) get fields from a macro", "Look whether it adds timestamps."}
          ]
        ),
      else:
        Verdict.refuted(
          signals,
          for(one <- without, do: "#{one.where}: the schema of #{one.table} has no timestamps"),
          without
        )
  end

  defp sort(node, made?) do
    calls = node |> Node.option("do") |> statements()
    fields = for %Node{value: "field", children: [name | _]} <- calls, do: Migrations.name(name)

    timestamps = Enum.find(calls, &(&1.value == "timestamps"))
    first? = timestamps != nil or time?(fields, ~w(inserted_at created_at))
    second? = timestamps != nil or time?(fields, ~w(updated_at modified_at))

    off =
      for name <- ~w(inserted_at updated_at),
          timestamps != nil,
          %Node{kind: :atom, value: "false"} <- [Node.option(timestamps, name)],
          do: name

    cond do
      first? and second? and off == [] -> :with
      first? or second? -> :partly
      Enum.any?(calls, &(&1.value not in @known)) -> :unknown
      made? -> :without
      true -> :elsewhere
    end
  end

  defp time?(fields, names), do: Enum.any?(names, &(&1 in fields))

  defp statements(nil), do: []

  defp statements(%Node{kind: :block, children: children}),
    do: Enum.filter(children, &(&1.kind in [:call, :var]))

  defp statements(%Node{} = node), do: [node]
end
