defmodule ShopWeb do
  @moduledoc false

  def controller do
    quote do
      use Phoenix.Controller
      import Ecto.Query
      unquote(helpers())
    end
  end

  def live_view do
    quote do
      use Phoenix.LiveView
      unquote(helpers())
    end
  end

  defp helpers do
    quote do
      alias Shop.Repo
    end
  end

  defmacro __using__(which) when is_atom(which) do
    apply(__MODULE__, which, [])
  end
end
