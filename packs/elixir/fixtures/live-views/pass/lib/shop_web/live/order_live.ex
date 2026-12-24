defmodule ShopWeb.OrderLive do
  use ShopWeb, :live_view

  @impl true
  def mount(_params, _session, socket) do
    if connected?(socket) do
      Phoenix.PubSub.subscribe(Shop.PubSub, "orders")
      send(self(), :load)
    end

    connected?(socket) && listen()
    {:ok, assign(socket, orders: [])}
  end

  @impl true
  def handle_info(:load, socket) do
    Process.send_after(self(), :late, 5_000)
    {:noreply, socket}
  end

  defp listen, do: ShopWeb.Endpoint.subscribe("prices")
end
