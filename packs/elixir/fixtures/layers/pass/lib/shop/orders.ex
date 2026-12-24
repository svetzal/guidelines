defmodule Shop.Orders do
  alias Shop.{Order, Repo}

  def ship(order) do
    with {:ok, _parcel} <- Shop.Carrier.send_parcel(order), do: Repo.delete(order)
  end

  def get(id), do: Repo.get(Order, id)
end
