defmodule ShopWeb.OrderLive do
  use ShopWeb, :live_view

  @impl true
  def mount(_params, _session, socket) do
    Phoenix.PubSub.subscribe(Shop.PubSub, "orders")
    send(self(), :load)
    {:ok, tick(socket)}
  end

  defp tick(socket) do
    :timer.send_interval(1_000, self(), :tick)
    socket
  end
end
