defmodule ShopWeb do
  def live_view do
    quote do
      use Phoenix.LiveView
      import ShopWeb.CoreComponents
    end
  end

  def live_component do
    quote do
      use Phoenix.LiveComponent
    end
  end

  def html do
    quote do
      use Phoenix.Component
    end
  end

  def controller do
    quote do
      use Phoenix.Controller, formats: [:html]
    end
  end

  defmacro __using__(which) when is_atom(which) do
    apply(__MODULE__, which, [])
  end
end
