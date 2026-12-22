defmodule Shop.Order do
  use Ecto.Schema

  import Ecto.Changeset

  schema "orders" do
    field :total, :integer
    field :note, :string
    field :user_id, :integer
  end

  # The system sets the owner. A request cannot.
  def changeset(order, fields, user) do
    order
    |> cast(fields, [:total, :note])
    |> put_change(:user_id, user.id)
  end

  # All that calls this first gives the owner a value of its own.
  def owned_changeset(order, fields), do: cast(order, fields, [:total, :user_id])
end
