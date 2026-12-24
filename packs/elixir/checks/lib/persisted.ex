defmodule Adherence.Persisted do
  @moduledoc """
  Does what the repository inserts and updates go through a changeset?

  A changeset that the project builds with a function counts, whatever that does.
  """

  @behaviour Adherence.Runner

  alias Adherence.{Judgement, Names, Node, Origins, Repositories, SourceModule, Verdict}
  alias Adherence.{Workspace}
  alias Adherence.Origin.Outside

  @one ~w(insert insert! insert_or_update insert_or_update! update update!)
  @many ~w(insert_all)
  @change Names.wanted(~w(Ecto.Changeset.change))

  @impl true
  def check(workspace, _config) do
    one = Repositories.calls(workspace, @one)
    many = Repositories.calls(workspace, @many)

    changes =
      for module <- Workspace.running_modules(workspace),
          {%Node{kind: :call} = node, _around} = place <- module.code,
          SourceModule.find_name(module, node, @change) != nil,
          do: {module, place, "change"}

    if one ++ many == [],
      do:
        Verdict.not_applicable(%{inserts_and_updates: 0}, [
          "the running system inserts and updates nothing with Ecto"
        ]),
      else: judge(one, many, changes, Origins.arguments(workspace))
  end

  defp judge(one, many, changes, given) do
    raw = for {module, {node, _}, _} <- one, kind(node) == :map, do: finding(module, node)

    outside =
      for {calls, position} <- [{one, 0}, {many, 1}, {changes, 1}],
          {module, {node, _} = place, _} <- calls,
          kind(node) != :map and not validated?(module, place),
          %Outside{checked?: false} = origin <- [origin(given, node, position)],
          do: {origin.only, Map.put(finding(module, node), :from, origin.source)}

    # With a whole map, the client chooses the fields too.
    whole = for {nil, finding} <- outside, do: finding
    named = for {only, finding} <- outside, only != nil, do: finding

    structs =
      for {module, {node, _}, _} <- one,
          kind(node) == :struct,
          one = finding(module, node),
          not Enum.any?(whole ++ named, &(&1.where == one.where)),
          do: one

    signals = %{
      inserts_and_updates: length(one) + length(many),
      raw_maps: raw,
      whole_maps_from_outside_without_a_cast: whole,
      fields_from_outside_without_a_cast: named,
      structs_of_the_system: structs
    }

    Judgement.of(
      signals,
      [
        {raw, "call(s) give the repository a map, and not a changeset"},
        {whole,
         "call(s) store a whole map from outside that no `cast` and no validation has seen"}
      ],
      "none of the #{signals.inserts_and_updates} insert(s) and update(s) visibly stores a map from outside without a `cast`",
      "A check cannot tell whether a changeset has every rule that its fields need.",
      [
        {named, "call(s) set fields to values from outside without a `cast` or a validation",
         "Look whether the code around them checks each value."},
        {structs, "insert(s) store a struct that the code fills in itself",
         "Look whether a rule of the schema, or a constraint, should count for it too."}
      ]
    )
  end

  # `struct |> change(name: name) |> validate_required([:name])`
  defp validated?(module, {_node, around}) do
    around
    |> Enum.take_while(&(&1.kind == :call))
    |> Enum.any?(
      &(&1
        |> then(fn node -> SourceModule.full_name(module, node) end)
        |> Names.base()
        |> String.starts_with?("validate_"))
    )
  end

  defp origin(given, node, position), do: given |> Map.get(node.id, []) |> Enum.at(position)

  # `%{record | name: name}` keeps the struct that it is given.
  defp kind(%Node{children: [%Node{children: [%Node{kind: :call, value: "|"}]} | _]}), do: :struct
  defp kind(%Node{children: [first | _]}), do: first.kind
  defp kind(%Node{}), do: nil

  defp finding(module, node), do: %{where: SourceModule.where(module, node), call: node.value}
end
