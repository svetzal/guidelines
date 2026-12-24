defmodule ShopWeb.OrderLive do
  use ShopWeb, :live_view

  def mount(_params, _session, socket) do
    {:ok, socket |> stream(:orders, []) |> assign(form: to_form(%{}), tags: [])}
  end

  def render(assigns) do
    ~H"""
    <.form for={@form} id="order-form" phx-submit="save" phx-change="check">
      <.input field={@form[:note]} />
      <input type="text" id="order-phone" phx-hook=".Phone" />
    </.form>
    <ul id="orders" phx-update="stream">
      <li id="orders-empty" class="hidden only:block">No orders yet</li>
      <li :for={{id, order} <- @streams.orders} id={id}>{order.note}</li>
    </ul>
    <span :for={tag <- @tags} id={"tag-#{tag.id}"}>{tag.name}</span>
    <%= if @tags == [] do %>
      <p id="hint">Add a tag</p>
    <% else %>
      <p id="hint">Choose a tag</p>
    <% end %>
    <div id="chart" phx-hook="Chart" data-points={@points}></div>
    <div id="map" phx-hook="Map" phx-update="ignore"></div>
    <div id="clock" phx-hook="Clock"></div>
    <script :type={Phoenix.LiveView.ColocatedHook} name=".Phone">
      export default {
        mounted() { this.el.addEventListener("input", () => {}) }
      }
    </script>
    """
  end
end
