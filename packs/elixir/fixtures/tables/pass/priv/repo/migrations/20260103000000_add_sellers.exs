defmodule Shop.Repo.Migrations.AddSellers do
  use Ecto.Migration

  def change do
    alter table(:orders) do
      add(:seller_id, references(:customers))
    end

    create(index(:orders, [:customer_id], where: "number IS NULL", name: :orders_open))
    drop(index(:orders, [:customer_id, :number], name: :orders_open))

    execute("CREATE INDEX orders_seller ON orders (seller_id)", "DROP INDEX orders_seller")
  end
end
