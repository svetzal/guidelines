defmodule Shop.Order do
  @moduledoc "An order, and the ways in which placing one can fail."

  use Ecto.Schema
  import Ecto.Changeset

  schema "orders" do
    field :quantity, :integer
  end

  def changeset(order, attrs) do
    order
    |> cast(attrs, [:quantity])
    |> validate_required([:quantity])
    |> validate_number(:quantity, greater_than: 0)
  end

  def place(0), do: {:error, :empty}
  def place(quantity) when quantity > 999, do: {:error, {:too_many, 999}}
  def place(quantity), do: {:ok, quantity}

  def place!(quantity) do
    case place(quantity) do
      {:ok, quantity} -> quantity
      {:error, reason} -> raise "cannot place the order: #{inspect(reason)}"
    end
  end
end
