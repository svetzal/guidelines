defmodule Shop.Orders do
  import Ecto.Query

  alias Shop.{Order, Repo}

  def list_orders(user_id),
    do: Repo.all(from o in Order, where: o.user_id == ^user_id)
end
