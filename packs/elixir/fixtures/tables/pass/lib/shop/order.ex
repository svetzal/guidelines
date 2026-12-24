defmodule Shop.Order do
  use Ecto.Schema

  schema "orders" do
    field(:number, :string)
    belongs_to(:customer, Shop.Customer)
    timestamps(type: :utc_datetime)
  end
end
