defmodule ShopWeb.PriceComponent do
  use ShopWeb, :live_component

  @impl true
  def render(assigns) do
    ~H"""
    <p id={@id}>{@price}</p>
    """
  end
end
