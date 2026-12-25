defmodule Shop.Quantity do
  @moduledoc "Reads a quantity from the text that a person typed."

  def parse(text) do
    case Integer.parse(text) do
      {quantity, ""} when quantity > 0 -> {:ok, quantity}
      _other -> {:error, :not_a_quantity}
    end
  end

  def parse_range(text) do
    with [first, last] <- String.split(text, "-"),
         {:ok, first} <- parse(first),
         {:ok, last} <- parse(last) do
      {:ok, first..last}
    else
      _other -> {:error, :not_a_range}
    end
  end
end
