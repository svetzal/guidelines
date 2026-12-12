defmodule Shop.Cart do
  @moduledoc "What somebody wants to buy."

  def total(prices), do: Enum.sum(prices)

  def add(prices, price) when price > 0, do: {:ok, [price | prices]}
  def add(_prices, _price), do: {:error, :not_a_price}

  def clear(_prices), do: :ok
end
