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

    live_session :require_authenticated_user,
      on_mount: [{ShopWeb.UserAuth, :require_authenticated}] do
      live "/orders", OrderLive
      live "/orders/:id", OrderLive, :show
    end
  end

  scope "/", ShopWeb do
    pipe_through :browser

    live_session :current_user, on_mount: [{ShopWeb.UserAuth, :mount_current_scope}] do
      live "/", HomeLive
    end
  end
end
