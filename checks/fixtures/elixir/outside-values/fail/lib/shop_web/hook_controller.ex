defmodule ShopWeb.HookController do
  use ShopWeb, :controller

  def create(conn, _params) do
    {:ok, body, conn} = read_body(conn)
    event = Jason.decode!(body, keys: :atoms)
    json(conn, %{received: event.id})
  end

  def preview(conn, params) do
    html(conn, params["template"] |> String.trim() |> EEx.eval_string(name: "you"))
  end

  def index(conn, _params) do
    fields = conn.query_params |> Map.keys() |> Enum.map(&String.to_atom/1)
    json(conn, Orders.list(fields))
  end
end
