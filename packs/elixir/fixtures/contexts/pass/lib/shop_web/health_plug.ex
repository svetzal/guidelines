defmodule ShopWeb.HealthPlug do
  @moduledoc "Asks whether the database answers. That reads no data."

  @behaviour Plug

  @impl true
  def init(options), do: options

  @impl true
  def call(conn, _options) do
    case Ecto.Adapters.SQL.query(Shop.Repo, "SELECT 1", []) do
      {:ok, _} -> Plug.Conn.send_resp(conn, 200, "ok")
      {:error, _} -> Plug.Conn.send_resp(conn, 503, "no database")
    end
  end
end
