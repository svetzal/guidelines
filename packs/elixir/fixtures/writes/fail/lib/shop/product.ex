defmodule Shop.Product do
  use Ecto.Schema
  import Ecto.Changeset

  schema "products" do
    field :sku, :string
    field :name, :string

    timestamps()
  end

  # The index on `sku` is not unique, so the database never answers with this error.
  def changeset(product, attrs) do
    product
    |> cast(attrs, [:sku, :name])
    |> unique_constraint(:sku)
  end

  # Two people can both pass this look.
  def name_changeset(product, attrs) do
    product
    |> cast(attrs, [:name])
    |> unsafe_validate_unique(:name, Shop.Repo)
  end
end
