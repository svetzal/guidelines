defmodule Adherence.FieldList do
  @moduledoc "The names in a list of fields, as far as the code writes them out."

  alias Adherence.Node

  @doc """
  The names in a list of atoms or strings, read through module attributes.

  nil when some of the list is made in a way that cannot be read here.
  """
  def names(_module, nil), do: nil
  def names(module, %Node{} = node), do: names(module, node, [])

  # `read` are the attributes on the way here.
  defp names(module, %Node{kind: :attribute, value: name}, read) do
    if name in read, do: raise(ArgumentError, "@#{name} of #{module.name} is made of itself")

    case module.attributes do
      %{^name => value} -> names(module, value, [name | read])
      _not_set -> nil
    end
  end

  defp names(module, %Node{kind: :list, children: items}, read) do
    Enum.reduce_while(items, MapSet.new(), fn item, names ->
      case item_names(module, item, read) do
        nil -> {:halt, nil}
        more -> {:cont, MapSet.union(names, more)}
      end
    end)
  end

  defp names(module, %Node{kind: :call, value: call, children: [left, right]}, read)
       when call in ["++", "--", "Enum.concat"] do
    left = names(module, left, read)
    right = names(module, right, read)

    cond do
      left == nil or right == nil -> nil
      call == "--" -> MapSet.difference(left, right)
      true -> MapSet.union(left, right)
    end
  end

  defp names(_module, %Node{}, _read), do: nil

  defp item_names(_module, %Node{kind: kind, value: name}, _read) when kind in [:atom, :string],
    do: MapSet.new([name])

  # `[:name | @others]`
  defp item_names(module, %Node{kind: :call, value: "|", children: [first, others]}, read) do
    others = names(module, others, read)

    if others != nil and first.kind in [:atom, :string],
      do: MapSet.put(others, first.value)
  end

  defp item_names(_module, %Node{}, _read), do: nil
end
