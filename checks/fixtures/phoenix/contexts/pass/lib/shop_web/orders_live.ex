defmodule ShopWeb.OrdersLive do
  use ShopWeb, :live_view

  # These only look like queries and calls of a repository.
  alias Shop.Forms.Repo

  def mount(_params, _session, socket) do
    orders = Orders.list(socket.assigns.customer)
    {:ok, assign(socket, orders: orders, draft: Repo.get(:draft), first: first(orders))}
  end

  # A form needs a changeset, and the context makes it.
  def handle_event("validate", %{"order" => fields}, socket) do
    changeset = Orders.change(%Shop.Order{}, fields)
    {:noreply, assign(socket, form: to_form(%Ecto.Changeset{changeset | action: :validate}))}
  end

  defp first(orders), do: Enum.at(orders, 0)
end
