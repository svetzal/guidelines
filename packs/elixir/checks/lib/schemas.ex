defmodule Adherence.Schemas do
  @moduledoc "The Ecto schemas of tables in a workspace."

  alias Adherence.{Migrations, Node, SourceModule, Workspace}

  @doc """
  `%{name of a module => schema}`. A schema has its `module`, its `table`, `keys` with the
  field behind each `belongs_to`, and `renamed?` when a field has another name in the
  database.
  """
  def all(workspace) do
    for module <- Workspace.running_modules(workspace),
        SourceModule.uses?(module, ["Ecto.Schema"]),
        {%Node{kind: :call, value: "schema", children: [table | _]} = node, _around} <-
          module.code,
        Migrations.name(table) != nil,
        reduce: %{},
        do: (all -> Map.put_new(all, module.name, schema(module, node, Migrations.name(table))))
  end

  defp schema(module, node, table) do
    fields = Node.walk(node)

    %{
      module: module,
      table: table,
      keys:
        for(
          %Node{kind: :call, value: "belongs_to", children: [name | _]} = field <- fields,
          Migrations.name(name) != nil,
          into: %{},
          do: {name.value, given_key(field) || name.value <> "_id"}
        ),
      renamed?:
        Enum.any?(fields, &(Node.call?(&1, ~w(field belongs_to)) and Node.option?(&1, "source"))) or
          Map.has_key?(module.attributes, "field_source_mapper") or
          Map.has_key?(module.attributes, "schema_prefix")
    }
  end

  defp given_key(field) do
    case Node.option(field, "foreign_key") do
      nil -> nil
      key -> Migrations.name(key)
    end
  end
end
