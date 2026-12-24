defmodule Shop.Orders do
  import Ecto.Query

  alias Shop.{Order, Repo}

  def list_orders(scope),
    do: Repo.all(from o in Order, where: o.user_id == ^scope.user.id)
end
