defmodule Shop.Catalogue do
  alias Shop.{Product, Repo, Stock}

  def add_product(attrs, count) do
    Repo.transaction(fn ->
      with {:ok, product} <- Repo.insert(Product.changeset(%Product{}, attrs)),
           {:ok, _stock} <- Repo.insert(stock(product, count)) do
        product
      else
        {:error, changeset} -> Repo.rollback(changeset)
      end
    end)
  end

  def move_product(product, attrs) do
    Ecto.Multi.new()
    |> Ecto.Multi.update(:product, Product.changeset(product, attrs))
    |> Ecto.Multi.insert(:stock, stock(product, 0))
    |> Repo.transaction()
  end

  # The unique index decides, also when two people ask at once.
  def put_stock(product, count) do
    Repo.insert(stock(product, count),
      on_conflict: {:replace, [:count]},
      conflict_target: :product_id
    )
  end

  # Two writes, and one can stay without the other: a question.
  def close(product, stock) do
    Repo.delete(stock)
    Repo.delete(product)
  end

  # Which conflict is meant is not said: a question.
  def import_product(attrs) do
    Repo.insert(Product.changeset(%Product{}, attrs), on_conflict: :nothing)
  end

  defp stock(product, count),
    do: Stock.changeset(%Stock{}, %{product_id: product.id, count: count})
end
