defmodule ShopWeb.UserAuth do
  import Plug.Conn

  def require_authenticated_user(conn, _opts) do
    if conn.assigns[:current_scope], do: conn, else: halt(conn)
  end

  def on_mount(:require_authenticated, _params, _session, socket), do: {:cont, socket}
  def on_mount(:mount_current_scope, _params, _session, socket), do: {:cont, socket}
end
