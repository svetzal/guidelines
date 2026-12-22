defmodule Adherence.Node do
  @moduledoc """
  One node of a syntax tree, and what it says by itself.

  A node has a kind, a line, a value and children. `Adherence.Syntax` makes them, with
  `x |> f(y)` as `f(x, y)` and every module by its full name:

      :module     `Shop.Repo`, with its full name as the value
      :call       `Repo.get(User, id)`: the value is "Shop.Repo.get" and the children
                  are the arguments. ":timer.sleep" for an Erlang module, ".assigns"
                  when the dot is on a value, which is then the first child, and a
                  bare "assert" for a local or imported name. Operators are calls too.
      :capture    `&String.to_atom/1`
      :fn         its clauses. For `&(&1 + 1)` the value is "&" and the child its body.
      :clause     `pattern -> body`, in `fn`, `case`, `with` and the like
      :defmodule  with its full name
      :define     `@fields [...]`, and `:attribute` for reading `@fields`
      :alias      the full name, and the short one as the child
      :text       an interpolated string, with its parts
      :block, :list, :tuple, :map, :struct, :atom, :string, :number, :var, :sigil, :other

  The nodes of a workspace are numbered in the order of the source: `id` is the number of
  a node, and `last` that of the last node in it. So a node holds exactly the ones with a
  number between the two, and no node needs to point at its parent. Where the nodes
  around one matter, `Adherence.Place` has them.
  """

  @enforce_keys [:id, :last, :kind, :line, :value, :children]
  defstruct @enforce_keys

  @type t :: %__MODULE__{
          id: non_neg_integer(),
          last: non_neg_integer(),
          kind: atom(),
          line: pos_integer(),
          value: String.t() | nil,
          children: [t()]
        }

  alias __MODULE__
  alias Adherence.Names

  @doc "Is it a call of one of these names?"
  def call?(%Node{kind: :call, value: value}, names), do: value in names
  def call?(%Node{}, _names), do: false

  @doc "Is it one of these atoms?"
  def atom?(%Node{kind: :atom, value: value}, names), do: value in names
  def atom?(%Node{}, _names), do: false

  @doc "Is this node somewhere inside the other?"
  def inside?(%Node{id: id}, %Node{id: first, last: last}), do: first < id and id <= last

  @doc "This node and everything in it, in the order of the source."
  def walk(%Node{} = node), do: walk(node, [])

  defp walk(node, rest), do: [node | List.foldr(node.children, rest, &walk/2)]

  @doc "Is this true of the node, or of anything in it?"
  def any?(%Node{} = node, question),
    do: question.(node) or Enum.any?(node.children, &any?(&1, question))

  @doc "`get` for a call of `Shop.Repo.get`."
  def base_name(%Node{value: value}), do: Names.base(value)

  @doc "How often a variable is written in this code."
  def count_variable(%Node{} = node, name) do
    node |> walk() |> Enum.count(&match?(%Node{kind: :var, value: ^name}, &1))
  end

  @doc "`[{name, node}]` for a keyword list, or `[]` for anything else."
  def keywords(%Node{kind: kind, children: items}) when kind in [:list, :map] do
    for %Node{kind: :tuple, children: [%Node{kind: :atom, value: name}, value]} <- items,
        reduce: [],
        do: (pairs -> List.keystore(pairs, name, 0, {name, value}))
  end

  def keywords(_node), do: []

  @doc "The keyword arguments at the end of a call, its blocks included."
  def options(%Node{children: arguments}) do
    for argument <- Enum.take(arguments, -2),
        {name, value} <- keywords(argument),
        reduce: [],
        do: (pairs -> List.keystore(pairs, name, 0, {name, value}))
  end

  @doc "The option of this name, or nil."
  def option(%Node{} = node, name) do
    case List.keyfind(options(node), name, 0) do
      {^name, value} -> value
      nil -> nil
    end
  end

  @doc "Has the call a block or an option of this name?"
  def option?(%Node{} = node, name), do: option(node, name) != nil

  @doc "The arguments of a call without its blocks."
  def arguments(%Node{children: arguments}) do
    {rest, last} = Enum.split(arguments, -1)
    if List.keymember?(Enum.flat_map(last, &keywords/1), "do", 0), do: rest, else: arguments
  end

  @doc "`{patterns, guard, body}` for each `->` in a block or an `fn`."
  def clauses(%Node{kind: kind, children: items}) when kind in [:fn, :list, :block] do
    for %Node{kind: :clause, children: [patterns, body]} <- items do
      {patterns, guard} = guarded(patterns.children)
      {patterns, guard, body}
    end
  end

  def clauses(%Node{}), do: []

  defp guarded([%Node{kind: :call, value: "when", children: patterns_and_guard}]) do
    {patterns, [guard]} = Enum.split(patterns_and_guard, -1)
    {patterns, guard}
  end

  defp guarded(patterns), do: {patterns, nil}
end
