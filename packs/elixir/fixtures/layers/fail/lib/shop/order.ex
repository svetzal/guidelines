defmodule Shop.Order do
  use Ecto.Schema

  schema "orders" do
    field :user_id, :integer
    field :note, :string

    timestamps()
  end
end
