defmodule Shop.Order do
  use Ecto.Schema

  schema "orders" do
    field :total, :integer
    belongs_to :customer, Shop.Customer
  end
end
