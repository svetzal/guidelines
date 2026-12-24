defmodule ShopWeb.PhotoLive do
  use ShopWeb, :live_view

  def mount(_params, _session, socket) do
    {:ok, allow_upload(socket, :photo, accept: ~w(.jpg .png), max_entries: 1)}
  end

  def handle_event("save", _params, socket) do
    consume_uploaded_entries(socket, :photo, fn %{path: path}, _entry ->
      bytes = File.read!(path)

      with {:ok, type} <- Shop.Image.type(bytes) do
        {:ok, Shop.Photos.store(bytes, type)}
      end
    end)

    {:noreply, socket}
  end
end
