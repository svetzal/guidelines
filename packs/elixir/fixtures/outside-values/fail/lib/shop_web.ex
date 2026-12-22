defmodule ShopWeb do
  @moduledoc "What each part of the web layer uses."

  def controller do
    quote do
      use Phoenix.Controller, formats: [:json]
      import Plug.Conn
      unquote(shared())
    end
  end

  def live_view do
    quote do
      use Phoenix.LiveView
      unquote(shared())
    end
  end

  defp shared do
    quote do
      alias Shop.Orders
    end
  end

  defmacro __using__(which) when is_atom(which), do: apply(__MODULE__, which, [])
end
