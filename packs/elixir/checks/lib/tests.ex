defmodule Adherence.Tests do
  @moduledoc "The tests that the suite of a workspace runs."

  alias Adherence.{Node, Place, SourceModule, Workspace}

  @macros ~w(feature property test)

  @doc "The macros that define a test."
  def macros, do: @macros

  @doc "Every test that runs, as `%{module: module, place: place, name: name}`."
  def all(%Workspace{modules: modules}) do
    for module <- modules,
        module.file.holds_tests?,
        {node, _around} = place <- module.code,
        Node.call?(node, @macros) and Node.option?(node, "do"),
        not Place.inside?(place, SourceModule.definitions()),
        not skipped?(place),
        do: %{module: module, place: place, name: name(node)}
  end

  defp name(node) do
    case Node.arguments(node) do
      [%Node{kind: :text, children: parts} | _] -> Enum.map_join(parts, &written/1)
      [%Node{value: value} | _] -> value || ""
      [] -> ""
    end
  end

  defp written(%Node{kind: :string, value: text}), do: text
  defp written(%Node{}), do: "\#{..}"

  # Is it left out of the run, by a tag on it, its `describe` or its module?
  defp skipped?({_node, [%Node{kind: :defmodule} | _]}), do: false

  defp skipped?({node, [%Node{kind: :block} = block | _]} = place),
    do: block |> tags_above(node) |> Enum.any?(&skips?/1) or skipped?(Place.parent(place))

  defp skipped?(place), do: skipped?(Place.parent(place))

  # The tags in a block that count for one of its children.
  defp tags_above(block, child) do
    for_all = Enum.filter(block.children, &tag?(&1, ~w(moduletag describetag)))

    just_above =
      block.children
      |> Enum.take_while(&(&1.id != child.id))
      |> Enum.reverse()
      |> Enum.take_while(&(&1.kind == :define))

    for_all ++ just_above
  end

  defp tag?(%Node{kind: kind, value: value}, names), do: kind == :define and value in names

  defp skips?(%Node{children: [said]} = tag) do
    tag?(tag, ~w(tag moduletag describetag)) and
      (Node.atom?(said, ["skip"]) or skip_option?(List.keyfind(Node.keywords(said), "skip", 0)))
  end

  defp skip_option?({"skip", value}), do: not Node.atom?(value, ["false", "nil"])
  defp skip_option?(nil), do: false
end
