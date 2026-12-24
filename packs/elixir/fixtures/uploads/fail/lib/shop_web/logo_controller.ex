defmodule ShopWeb.LogoController do
  use Phoenix.Controller, formats: [:html]

  # The browser says what the file is, and nothing looks at the file.
  def create(conn, %{"logo" => %Plug.Upload{} = upload}) do
    if upload.content_type == "image/png" do
      File.cp!(upload.path, "priv/logo.png")
      redirect(conn, to: "/")
    else
      send_resp(conn, 415, "")
    end
  end
end
