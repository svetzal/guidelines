defmodule Shop.SlowCarrier do
  use GenServer

  # What is tested calls this, as it calls the real one.
  def connect(url), do: GenServer.start_link(__MODULE__, url)

  @impl true
  def init(url), do: {:ok, url}
end
