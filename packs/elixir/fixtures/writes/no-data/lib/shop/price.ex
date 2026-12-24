defmodule Shop.Price do
  @moduledoc "Works out what an order costs."

  def total(lines), do: Enum.reduce(lines, 0, &(&1.price * &1.count + &2))
end
