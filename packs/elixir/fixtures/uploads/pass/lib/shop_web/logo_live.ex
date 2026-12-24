defmodule ShopWeb.LogoLive do
  use ShopWeb, :live_view

  # The file goes to the server as soon as it is chosen, and is stored on submit: a question.
  def mount(_params, _session, socket) do
    {:ok, allow_upload(socket, :logo, accept: ~w(.png), auto_upload: true)}
  end

  def handle_event("save", _params, socket) do
    consume_uploaded_entries(socket, :logo, fn %{path: path}, _entry ->
      {:ok, Shop.Photos.store(File.read!(path), "image/png")}
    end)

    {:noreply, socket}
  end
end
