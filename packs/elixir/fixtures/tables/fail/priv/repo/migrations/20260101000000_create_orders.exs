defmodule Shop.Repo.Migrations.CreateOrders do
  use Ecto.Migration

  def change do
    create table(:orders) do
      add(:number, :string)
    end

    create table("events") do
      add(:name, :string)

      add(
        :order_id,
        references("orders", on_delete: :delete_all),
        null: false
      )

      add(:parent_id, references(:events))
      timestamps()
    end

    create(index("events", [:name, :order_id]))
    create(index(:events, [:parent_id]))
  end
end
