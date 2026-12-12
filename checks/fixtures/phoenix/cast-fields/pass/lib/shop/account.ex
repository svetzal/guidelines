defmodule Shop.Account do
  use Ecto.Schema

  schema "accounts" do
    field :name, :string
    field :is_admin, :boolean
  end

  def changeset(account, fields), do: Ecto.Changeset.cast(account, fields, [:name])

  # The page where one administrator appoints another has a changeset of its own.
  def admin_changeset(account, fields), do: Ecto.Changeset.cast(account, fields, [:is_admin])
end
