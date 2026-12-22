defmodule Adherence.AtomMakers do
  @moduledoc "Does text from outside the project become an atom?"

  @behaviour Adherence.Runner

  alias Adherence.{Names, Node, Sinks, SourceModule}

  # `{call, the argument that holds the names}`. Interpolation in an atom, `:"a_\#{b}"`,
  # is a call of `:erlang.binary_to_atom`.
  @makers %{
    ":erlang.binary_to_atom" => 0,
    ":erlang.list_to_atom" => 0,
    ":xmerl_scan.string" => 0,
    "List.to_atom" => 0,
    "Module.concat" => :all,
    "String.to_atom" => 0
  }

  # These make an atom of every key of a document when their options ask for it.
  @decoders ~w(Jason.decode Jason.decode! Poison.decode Poison.decode!)

  # These make an atom of every name in source code unless their options say otherwise.
  @parsers ~w(Code.string_to_quoted Code.string_to_quoted!)

  @parser_limits ~w(existing_atoms_only static_atoms_encoder)

  @names Names.wanted(Map.keys(@makers) ++ @decoders ++ @parsers)

  @impl true
  def check(workspace, _config) do
    Sinks.check(workspace, &names_argument/2, %{
      name: "atom_makers",
      do: "make atoms",
      fault: "make an atom of text from outside the project",
      doubt: "call(s) make an atom of a value whose origin the code does not show",
      ask: "Whether the number of different values has a limit is for a reader to judge."
    })
  end

  defp names_argument(module, node) do
    case SourceModule.find_name(module, node, @names) do
      nil ->
        nil

      name when name in @decoders ->
        if node |> Node.option("keys") |> atoms?(), do: 0

      name when name in @parsers ->
        if not Enum.any?(@parser_limits, &Node.option?(node, &1)), do: 0

      name ->
        Map.fetch!(@makers, name)
    end
  end

  defp atoms?(%Node{kind: :atom, value: "atoms"}), do: true
  defp atoms?(%Node{kind: :capture, value: "String.to_atom"}), do: true
  defp atoms?(_keys), do: false
end
