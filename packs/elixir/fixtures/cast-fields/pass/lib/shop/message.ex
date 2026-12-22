defmodule Shop.Message do
  use Ecto.Schema

  import Ecto.Changeset

  schema "messages" do
    field :text, :string
    field :role, :string
  end

  # The role is who wrote the message, the customer or the shop.
  def changeset(message, fields), do: cast(message, fields, [:text, :role])
end
