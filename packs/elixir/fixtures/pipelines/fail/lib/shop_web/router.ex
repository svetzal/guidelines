defmodule ShopWeb.Router do
  use Phoenix.Router

  pipeline :browser do
    plug(:accepts, ["html"])
    plug(:fetch_session)
    plug(:fetch_live_flash)
    plug(:put_secure_browser_headers)
  end

  pipeline :public do
    plug(:accepts, ["html", "json"])
  end

  scope "/" do
    pipe_through(:browser)
    get("/", ShopWeb.PageController, :home)
  end

  scope "/public" do
    pipe_through(:public)
    get("/", ShopWeb.PageController, :about)
  end
end
