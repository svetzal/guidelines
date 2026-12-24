defmodule ShopWeb.OrderLive do
  use ShopWeb, :live_view

  def mount(_params, _session, socket) do
    user_id = socket.assigns.current_scope.user.id
    {:ok, assign(socket, orders: Shop.Orders.list_orders(user_id), seen: seen(socket))}
  end

  def render(assigns) do
    ~H"""
    <p>{@current_user.email}</p>
    """
  end

  defp seen(socket), do: Shop.Orders.list_orders(socket.assigns.current_scope.user.id)
end
