defmodule Shop.Stock do
  @moduledoc "Keeps count of what is on the shelf."

  use GenServer

  def start_link(count), do: GenServer.start_link(__MODULE__, count)

  @impl true
  def init(count), do: {:ok, count}

  @impl true
  def handle_cast(:sell, count), do: {:noreply, count - 1}

  @impl true
  def handle_call(:count, _from, count), do: {:reply, count, count}
end
