defmodule Shop.Application do
  use Application

  # It starts both layers, so it knows both.
  @impl true
  def start(_type, _args) do
    Supervisor.start_link([Shop.Repo, ShopWeb.Endpoint], strategy: :one_for_one)
  end
end
