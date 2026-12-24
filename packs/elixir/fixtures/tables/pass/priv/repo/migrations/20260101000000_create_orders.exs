defmodule Shop.Repo.Migrations.CreateOrders do
  use Ecto.Migration

  def change do
    create table(:customers) do
      add(:name, :string)
      timestamps()
    end

    create table(:orders) do
      add(:number, :string)
      add(:customer_id, references(:customers, on_delete: :delete_all), null: false)
      timestamps()
    end

    create(index(:orders, [:customer_id, :number]))

    create table(:tokens) do
      add(:value, :binary)
      add(:owner_id, references(:customers))
      timestamps(updated_at: false)
    end

    create table(:favourites, primary_key: false) do
      add(:customer_id, references(:customers), primary_key: true)
      add(:order_id, references(:orders), primary_key: true)
    end

    create(index(:favourites, [:order_id]))
  end
end
