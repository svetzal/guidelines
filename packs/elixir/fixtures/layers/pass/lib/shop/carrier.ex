defmodule Shop.Carrier do
  @callback send_parcel(struct()) :: {:ok, map()} | {:error, term()}

  def send_parcel(order), do: impl().send_parcel(order)

  defp impl, do: Application.get_env(:shop, :carrier, Shop.Carrier.Http)
end
