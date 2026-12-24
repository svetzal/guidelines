defmodule Shop.Order do
  use Ecto.Schema

  schema "orders" do
    field(:number, :string)
  end
end
