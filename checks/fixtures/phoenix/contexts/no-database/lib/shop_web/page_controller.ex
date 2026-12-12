defmodule ShopWeb.PageController do
  use Phoenix.Controller

  def home(conn, _params), do: text(conn, "Open from nine to five")
end
