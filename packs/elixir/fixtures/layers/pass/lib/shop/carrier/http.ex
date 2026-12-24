defmodule Shop.Carrier.Http do
  @behaviour Shop.Carrier

  @impl true
  def send_parcel(order), do: Req.post("https://carrier.example/parcels", json: %{id: order.id})
end
