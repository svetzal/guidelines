defmodule ShopWeb.PhotoLive do
  use Phoenix.LiveView

  @folder "/srv/photos"

  def handle_event("save", _params, socket) do
    consume_uploaded_entries(socket, :photo, fn %{path: path}, entry ->
      name = Ecto.UUID.generate() <> Path.extname(entry.client_name)
      File.cp!(path, Path.join(@folder, name))
      {:ok, %{name: name, shown_as: entry.client_name}}
    end)

    {:noreply, socket}
  end

  def handle_event("keep", _params, socket) do
    consume_uploaded_entries(socket, :photo, fn %{path: path}, entry ->
      name = Shop.Names.safe(entry.client_name)
      {:ok, File.cp!(path, Path.join(@folder, name))}
    end)

    {:noreply, socket}
  end
end
