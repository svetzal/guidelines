defmodule ShopWeb.PhotoLive do
  use ShopWeb, :live_view

  def mount(_params, _session, socket) do
    {:ok,
     allow_upload(socket, :photo,
       accept: :any,
       auto_upload: true,
       progress: &handle_progress/3
     )}
  end

  # Stored before the person presses the button.
  defp handle_progress(:photo, entry, socket) do
    if entry.done? do
      consume_uploaded_entry(socket, entry, fn %{path: path} ->
        {:ok, File.cp!(path, "priv/photos/" <> Ecto.UUID.generate())}
      end)
    end

    {:noreply, socket}
  end
end
