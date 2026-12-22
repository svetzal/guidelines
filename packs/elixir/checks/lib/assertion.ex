defmodule Adherence.Assertion do
  @moduledoc "Which calls are assertions, as their names say it."

  alias Adherence.Node

  @doc "`assert x`, `assert_receive`, `MyHelpers.assert_total(x)`, and not `assert true`."
  def assertion?(%Node{kind: kind} = node) when kind in [:call, :capture],
    do: node |> Node.base_name() |> asserts?() and not always_true?(node)

  def assertion?(%Node{}), do: false

  defp asserts?(name) do
    String.starts_with?(name, ["assert", "refute"]) or
      String.contains?(name, ["_assert", "_refute"])
  end

  # The one child of the capture `&assert/1` is its arity, and no claim.
  defp always_true?(%Node{kind: :call, value: "assert", children: [claim | _]}),
    do: truthy_literal?(claim)

  defp always_true?(%Node{}), do: false

  defp truthy_literal?(%Node{kind: :atom, value: value}), do: value not in ["false", "nil"]
  defp truthy_literal?(%Node{kind: kind}), do: kind in [:string, :number]
end
