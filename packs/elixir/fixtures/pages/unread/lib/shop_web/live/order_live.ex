defmodule ShopWeb.OrderLive do
  use ShopWeb, :live_view

  # The `div` has no end, so the reader does not know what is in what.
  def render(assigns) do
    ~H"""
    <div id="orders">
      <.form for={@changeset} phx-submit="save">
        <input type="text" phx-hook="Phone" />
      </.form>
    """
  end
end
