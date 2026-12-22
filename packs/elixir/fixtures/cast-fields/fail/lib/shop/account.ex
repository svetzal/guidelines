defmodule Shop.Account do
  use Ecto.Schema

  schema "accounts" do
    field :name, :string
    field :is_admin, :boolean
    field :confirmed_at, :utc_datetime
  end

  def changeset(account, fields) do
    allowed = ~w(name is_admin confirmed_at)a
    Ecto.Changeset.cast(account, fields, allowed)
  end
end
