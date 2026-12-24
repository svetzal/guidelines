defmodule ShopWeb.PhotoController do
  use Phoenix.Controller

  def create(conn, %{"photo" => %Plug.Upload{path: path, filename: filename}}) do
    name = "#{System.unique_integer([:positive])}-#{String.downcase(filename)}"
    File.rename!(path, "/srv/photos/#{name}")
    send_resp(conn, 201, "")
  end

  def replace(conn, %{"photo" => upload}) do
    target = Path.join("/srv/photos", upload.filename)
    File.cp!(upload.path, target)
    send_resp(conn, 200, "")
  end
end
