defmodule Shop.Rate do
  use Ecto.Schema

  # A table of the bank.
  schema "exchange_rates" do
    field(:rate, :decimal)
  end
end
