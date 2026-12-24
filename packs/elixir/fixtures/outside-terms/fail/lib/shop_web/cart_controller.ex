defmodule ShopWeb.CartController do
  use Phoenix.Controller

  def show(conn, %{"cart" => cart}) do
    bytes = Base.url_decode64!(cart)
    json(conn, :erlang.binary_to_term(bytes))
  end

  def index(conn, _params) do
    json(conn, conn.cookies["cart"] |> :erlang.binary_to_term())
  end
end
