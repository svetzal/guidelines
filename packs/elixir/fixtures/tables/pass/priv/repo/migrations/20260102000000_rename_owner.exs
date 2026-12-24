defmodule Shop.Repo.Migrations.RenameOwner do
  use Ecto.Migration

  def up do
    rename(table(:tokens), :owner_id, to: :customer_id)
    create(unique_index(:tokens, :customer_id))
  end

  def down do
    drop(index(:tokens, :customer_id))
    rename(table(:tokens), :customer_id, to: :owner_id)
  end
end
