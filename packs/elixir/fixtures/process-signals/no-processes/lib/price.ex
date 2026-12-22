defmodule Shop.Price do
  @moduledoc false

  def with_tax(price), do: price * 1.13
end
