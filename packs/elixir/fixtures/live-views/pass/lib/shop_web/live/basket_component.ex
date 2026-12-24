defmodule ShopWeb.BasketComponent do
  use ShopWeb, :live_component

  @impl true
  def handle_event("add", _params, socket), do: {:noreply, update(socket, :count, &(&1 + 1))}

  @impl true
  def render(assigns) do
    ~H"""
    <button id={@id} phx-click="add" phx-target={@myself}>{@count}</button>
    """
  end
end
