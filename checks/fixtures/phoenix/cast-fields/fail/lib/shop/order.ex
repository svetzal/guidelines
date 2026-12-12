defmodule Shop.Order do
  use Ecto.Schema

  import Ecto.Changeset

  @fields [:total, :note]
  @all_fields @fields ++ [:user_id]

  schema "orders" do
    field :total, :integer
    field :note, :string
    field :user_id, :integer
  end

  def changeset(order, fields) do
    order
    |> cast(fields, @all_fields)
    |> validate_required(@fields)
  end
end
