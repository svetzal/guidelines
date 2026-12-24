defmodule Shop.Address do
  use Ecto.Schema

  @primary_key false
  embedded_schema do
    field(:street, :string)
  end
end
