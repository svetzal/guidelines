defmodule Shop.Event do
  use Ecto.Schema

  schema "events" do
    field(:name, :string)
    timestamps()
  end
end
