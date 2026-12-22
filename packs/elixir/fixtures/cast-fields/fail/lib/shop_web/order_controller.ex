defmodule ShopWeb.OrderController do
  use Phoenix.Controller

  def create(conn, %{"order" => fields}) do
    with {:ok, _order} <- Shop.Orders.place(fields), do: text(conn, "done")
  end
end
