defmodule ShopWeb.OrderLive do
  use ShopWeb, :live_view

  def mount(_params, _session, socket) do
    {:ok, assign(socket, orders: Shop.Orders.list_orders(socket.assigns.current_scope))}
  end

  def render(assigns) do
    ~H"""
    <p>{@current_scope.user.email}</p>
    <ul>
      <li :for={order <- @orders}>{order.note}</li>
    </ul>
    """
  end
end
