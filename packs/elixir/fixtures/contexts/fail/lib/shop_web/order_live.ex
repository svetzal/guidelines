defmodule ShopWeb.OrderLive do
  use ShopWeb, :live_view

  alias Shop.{Order, Repo, Totals}

  def mount(%{"id" => id}, _session, socket) do
    order = id |> load() |> Repo.preload(:customer)
    {:ok, assign(socket, order: order, total: Totals.of(order))}
  end

  defp load(id), do: Repo.get!(Order, id)
end
