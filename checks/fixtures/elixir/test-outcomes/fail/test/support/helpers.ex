defmodule Shop.Helpers do
  @moduledoc false

  alias Shop.Cart

  def filled(prices), do: Enum.reduce(prices, [], &[&1 | &2])

  def print_total(prices), do: IO.inspect(Cart.total(prices))
end
