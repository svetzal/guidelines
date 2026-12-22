defmodule Adherence.Place do
  @moduledoc """
  A node with the nodes around it: `{node, [parent, grandparent, ..]}`, out to the file.

  The nodes around a place are shared between places. Never send places to another
  process: a message copies each of them whole, once for every place.
  """

  alias Adherence.Node

  @type t :: {Node.t(), [Node.t()]}

  @doc "The places of a node and of everything in it, in the order of the source."
  def walk({%Node{}, _around} = place), do: walk(place, [])

  defp walk({node, around} = place, rest) do
    inner = [node | around]
    [place | List.foldr(node.children, rest, &walk({&1, inner}, &2))]
  end

  @doc """
  The places in a module, without the module itself. Of a module inside it only the
  `defmodule` counts.
  """
  def walk_module({node, around}), do: walk_children(node, around, [])

  defp walk_children(node, around, rest) do
    inner = [node | around]

    List.foldr(node.children, rest, fn
      %Node{kind: :defmodule} = child, rest -> [{child, inner} | rest]
      child, rest -> [{child, inner} | walk_children(child, inner, rest)]
    end)
  end

  @doc "Is it inside a call of one of these names?"
  def inside?({_node, around}, names), do: Enum.any?(around, &Node.call?(&1, names))

  @doc "The nearest call of one of these names around a place, or nil."
  def enclosing({_node, around}, names), do: Enum.find(around, &Node.call?(&1, names))

  @doc "The place of the parent."
  def parent({_node, [parent | around]}), do: {parent, around}

  @doc "The places around this one, from the inside out."
  def ancestors({_node, []}), do: []

  def ancestors(place) do
    parent = parent(place)
    [parent | ancestors(parent)]
  end

  @doc "Is it an expression of a body, so that nothing takes its value?"
  def statement?({_node, [%Node{kind: :block} | _]}), do: true

  # `do: expression` is a pair in the options of the call.
  def statement?({node, [%Node{kind: :tuple, children: [first, second | _]} | _]}),
    do: Node.atom?(first, ["do"]) and second.id == node.id

  def statement?(_place), do: false
end
