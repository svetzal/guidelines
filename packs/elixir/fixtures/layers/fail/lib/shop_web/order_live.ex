defmodule ShopWeb.OrderLive do
  use ShopWeb, :live_view

  def handle_event("track", %{"id" => id}, socket) do
    {:ok, answer} = Req.get("https://carrier.example/parcels/" <> id)
    {:noreply, socket |> assign(answer: answer.body) |> push_redirect(to: "/orders")}
  end

  def render(assigns) do
    ~L"""
    <%= live_patch "More", to: "/orders?page=2" %>
    """
  end
end
