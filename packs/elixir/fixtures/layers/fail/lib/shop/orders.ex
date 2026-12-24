defmodule Shop.Orders do
  alias Shop.{Order, Repo}
  alias ShopWeb.Endpoint

  def ship(id) do
    order = Repo.get(Order, id)
    Req.post!("https://carrier.example/parcels", json: %{id: order.id})
    Endpoint.broadcast("orders", "shipped", %{id: id})
  end
end
