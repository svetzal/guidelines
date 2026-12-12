defmodule ShopWeb do
  @moduledoc false

  def live_view do
    quote do
      use Phoenix.LiveView
      alias Shop.Orders
    end
  end

  defmacro __using__(which), do: apply(__MODULE__, which, [])
end
