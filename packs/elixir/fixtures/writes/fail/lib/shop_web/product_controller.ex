defmodule ShopWeb.ProductController do
  use Phoenix.Controller, formats: [:html]

  def update(conn, %{"id" => id, "product" => params}) do
    product = Shop.Repo.get!(Shop.Product, id)
    {:ok, _product} = Shop.Catalogue.update_product(product, params)
    redirect(conn, to: "/")
  end
end
