defmodule Shop.Repo.Migrations.CreateProducts do
  use Ecto.Migration

  def change do
    create table(:products) do
      add :sku, :string, null: false
      add :price, :integer, null: false
      add :shelf_id, references(:shelves)

      timestamps()
    end

    create unique_index(:products, [:sku])
    create constraint(:products, :price_must_be_positive, check: "price > 0")
    create index(:products, [:shelf_id])

    create table(:stocks) do
      add :product_id, references(:products), null: false
      add :count, :integer, null: false
      add :label, :string

      timestamps()
    end

    create unique_index(:stocks, [:product_id])
    create unique_index(:stocks, [:label])
  end
end
