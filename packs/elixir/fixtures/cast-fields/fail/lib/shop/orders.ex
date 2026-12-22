defmodule Shop.Orders do
  alias Shop.Order

  def place(fields), do: %Order{} |> Order.changeset(fields) |> Shop.Repo.insert()
end
