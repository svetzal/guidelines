defmodule ShopWeb.Router do
  use Phoenix.Router

  pipeline :browser do
    plug(:accepts, ["html"])
    plug(:fetch_session)
    plug(:protect_from_forgery)
    plug(:put_secure_browser_headers, %{"content-security-policy" => "default-src 'self'"})
  end

  pipeline :api do
    plug(:accepts, ["json"])
  end

  # Partners show this page in a frame, so it has no session and no frame header.
  pipeline :embedded do
    plug(:accepts, ["html"])
  end

  pipeline :admin do
    plug(:accepts, ["html"])
    plug(:fetch_session)
  end

  scope "/admin" do
    pipe_through(:browser)

    scope "/reports" do
      pipe_through([:admin])
      get("/", ShopWeb.ReportController, :index)
    end
  end
end
