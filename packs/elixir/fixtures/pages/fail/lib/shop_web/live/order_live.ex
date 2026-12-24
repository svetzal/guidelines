defmodule ShopWeb.OrderLive do
  use ShopWeb, :live_view

  def render(assigns) do
    ~H"""
    <.form for={@changeset} phx-submit="save">
      <input type="text" phx-hook="Phone" />
    </.form>
    <ul id="orders">
      <li :for={{_id, order} <- @streams.orders}>{order.note}</li>
    </ul>
    <div phx-update="stream">
      <p :for={{id, note} <- @streams.notes} id={id}>{note.text}</p>
    </div>
    <div id="log" phx-update="append">{@line}</div>
    <% Enum.each(@tags, fn tag -> %>
      <span>{tag.name}</span>
    <% end) %>
    <span :for={tag <- @tags} id="tag">{tag.name}</span>
    <p id="total">{@total}</p>
    <p id="total">{@tax}</p>
    <script>
      document.getElementById("orders").focus()
    </script>
    """
  end
end
