defmodule ShopWeb.PhotoLive do
  use Phoenix.LiveView

  def handle_event("save", _params, socket) do
    consume_uploaded_entries(socket, :photo, fn %{path: path}, entry ->
      File.cp!(path, Path.join("/srv/photos", entry.client_name))
      {:ok, entry.client_name}
    end)

    {:noreply, socket}
  end
end
