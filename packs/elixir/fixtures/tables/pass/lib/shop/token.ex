defmodule Shop.Token do
  use Ecto.Schema

  schema "tokens" do
    field(:value, :binary)
    belongs_to(:customer, Shop.Customer)
    timestamps(updated_at: false)
  end
end
