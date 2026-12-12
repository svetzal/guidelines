defmodule ShopWeb.AccountLive do
  use Phoenix.LiveView

  def handle_event("save", %{"account" => fields}, socket) do
    changeset = Shop.Account.changeset(socket.assigns.account, fields)
    {:noreply, assign(socket, form: to_form(changeset))}
  end
end
