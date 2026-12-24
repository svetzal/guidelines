defmodule Shop.Customer do
  use Ecto.Schema

  schema "customers" do
    field(:name, :string)
    field(:inserted_at, :utc_datetime)
    field(:updated_at, :utc_datetime)
  end
end
