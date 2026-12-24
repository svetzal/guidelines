defmodule ShopWeb.Router do
  use Phoenix.Router
  import Phoenix.LiveView.Router
  import ShopWeb.UserAuth

  pipeline :browser do
    plug :accepts, ["html"]
    plug :fetch_session
    plug :protect_from_forgery
    plug :put_secure_browser_headers
  end

  scope "/", ShopWeb do
    pipe_through [:browser, :require_authenticated_user]

    live_session :orders, on_mount: [{ShopWeb.UserAuth, :require_authenticated}] do
      live "/orders", OrderLive
    end

    # The same as `:orders`, and a move between the two loads the page again.
    live_session :returns, on_mount: [{ShopWeb.UserAuth, :require_authenticated}] do
      live "/returns", ReturnLive
    end

    # Only the plug asks who it is, and a move over the socket does not run it.
    live "/invoices", InvoiceLive
  end
end
