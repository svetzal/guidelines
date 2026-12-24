defmodule Shop.Cache do
  def read(path), do: path |> File.read!() |> :erlang.binary_to_term()

  def copy(order), do: order |> :erlang.term_to_binary() |> :erlang.binary_to_term()

  def fixed, do: :erlang.binary_to_term(<<131, 97, 1>>)
end
