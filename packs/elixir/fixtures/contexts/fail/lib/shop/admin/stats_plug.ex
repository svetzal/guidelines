defmodule Shop.Admin.StatsPlug do
  # Its name does not say that it answers requests.
  @behaviour Plug

  alias Shop.Repo, as: Database

  def init(options), do: options

  def call(conn, _options) do
    %{rows: rows} = Database.query!("SELECT count(*) FROM orders")
    Plug.Conn.assign(conn, :counts, rows)
  end
end
