defmodule Shop.Repo.Migrations.DropTheIndex do
  use Ecto.Migration

  def change do
    drop(index(:events, [:parent_id]))
  end
end
