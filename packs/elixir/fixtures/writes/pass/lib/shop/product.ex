defmodule Shop.Product do
  use Ecto.Schema
  import Ecto.Changeset

  schema "products" do
    field :sku, :string
    field :price, :integer
    field :shelf_id, :integer

    timestamps()
  end

  def changeset(product, attrs) do
    product
    |> cast(attrs, [:sku, :price, :shelf_id])
    |> validate_required([:sku, :price])
    |> validate_number(:price, greater_than: 0)
    |> unsafe_validate_unique(:sku, Shop.Repo)
    |> unique_constraint(:sku)
    |> check_constraint(:price, name: :price_must_be_positive)
    |> foreign_key_constraint(:shelf_id)
  end
end
