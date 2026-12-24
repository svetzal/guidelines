defmodule ShopWeb.CartController do
  use Phoenix.Controller

  def show(conn, %{"cart" => cart}) do
    {:ok, bytes} = Base.url_decode64(cart)
    json(conn, Plug.Crypto.non_executable_binary_to_term(bytes, [:safe]))
  end

  def update(conn, %{"cart" => cart}) do
    json(conn, :erlang.binary_to_term(cart, [:safe]))
  end
end
