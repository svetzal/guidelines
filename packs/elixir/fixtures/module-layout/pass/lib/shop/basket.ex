defmodule Shop.Basket do
  use GenServer

  def start_link(items), do: GenServer.start_link(__MODULE__, items)

  @impl true
  def init(items), do: {:ok, sorted(items)}

  defp sorted(items), do: Enum.sort(items)

  # GenServer calls it, and no other module.
  @impl true
  def handle_call(:items, _from, items), do: {:reply, items, items}
end

defmodule Shop.Discount do
  @moduledoc "It has nothing to do with the basket: a question."
end
