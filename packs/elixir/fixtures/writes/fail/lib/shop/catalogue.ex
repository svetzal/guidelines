defmodule Shop.Catalogue do
  alias Shop.{Product, Repo}

  # The first product stays when the second is refused.
  def add_pair(first, second) do
    Repo.transaction(fn ->
      with {:ok, one} <- Repo.insert(Product.changeset(%Product{}, first)),
           {:ok, two} <- Repo.insert(Product.changeset(%Product{}, second)) do
        {:ok, {one, two}}
      end
    end)
  end

  # Nobody sees that one was refused.
  def add_all(list) do
    Repo.transaction(fn ->
      Enum.each(list, fn attrs -> Repo.insert(Product.changeset(%Product{}, attrs)) end)
    end)
  end

  # Two people who ask at once both find nothing.
  def find_or_add(sku) do
    case Repo.get_by(Product, sku: sku) do
      nil -> Repo.insert(Product.changeset(%Product{}, %{sku: sku}))
      product -> {:ok, product}
    end
  end

  def update_product(product, params) do
    product
    |> Ecto.Changeset.change(params)
    |> Repo.update()
  end

  def add_raw(sku), do: Repo.insert(%{sku: sku})
end
