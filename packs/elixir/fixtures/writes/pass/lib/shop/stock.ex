defmodule Shop.Stock do
  use Ecto.Schema
  import Ecto.Changeset

  schema "stocks" do
    field :product_id, :integer
    field :count, :integer
    field :label, :string

    timestamps()
  end

  # Nothing here names the unique index on `label`: a question.
  def changeset(stock, attrs), do: cast(stock, attrs, [:product_id, :count, :label])
end
