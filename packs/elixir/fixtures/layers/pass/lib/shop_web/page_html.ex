defmodule ShopWeb.PageHTML do
  use ShopWeb, :html

  def home(assigns) do
    ~H"""
    <.link navigate="/orders">Orders</.link>
    <.link patch="/?page=2">More</.link>
    """
  end
end
