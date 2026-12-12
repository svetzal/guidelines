defmodule ShopWeb.OrderController do
  # This gives it an alias of the repository, and the query macros.
  use ShopWeb, :controller

  def index(conn, %{"customer" => customer}) do
    orders =
      Shop.Order
      |> where([order], order.customer_id == ^customer)
      |> order_by(:id)
      |> Repo.all()

    render(conn, :index, orders: orders)
  end
end
