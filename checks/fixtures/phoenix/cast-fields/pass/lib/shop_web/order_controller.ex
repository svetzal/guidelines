defmodule ShopWeb.OrderController do
  use Phoenix.Controller

  alias Shop.{Account, Message, Order}

  def create(conn, %{"order" => fields}) do
    Order.changeset(%Order{}, fields, conn.assigns.user)
    Order.owned_changeset(%Order{}, Map.put(fields, "user_id", conn.assigns.user.id))
    Order.owned_changeset(%Order{}, Map.take(fields, ["total"]))
    Order.owned_changeset(%Order{}, %{total: fields["total"], user_id: conn.assigns.user.id})
    text(conn, "done")
  end

  def say(conn, %{"message" => fields}) do
    Message.changeset(%Message{}, fields)
    text(conn, "done")
  end

  def appoint(conn, %{"account" => fields}) do
    Account.admin_changeset(%Account{}, fields)
    text(conn, "done")
  end
end
