defmodule Shop.Orders do
  @moduledoc "The context: it holds the queries, and who may read what."

  import Ecto.Query

  alias Shop.{Order, Repo}

  def list(customer) do
    Order
    |> where([order], order.customer_id == ^customer.id)
    |> Repo.all()
    |> Repo.preload(:customer)
  end

  def change(order, fields \\ %{}), do: Ecto.Changeset.cast(order, fields, [:total])
end
