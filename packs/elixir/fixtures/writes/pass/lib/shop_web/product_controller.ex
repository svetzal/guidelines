defmodule ShopWeb.ProductController do
  use Phoenix.Controller, formats: [:html]

  def create(conn, %{"product" => params}) do
    case Shop.Catalogue.add_product(params, 0) do
      {:ok, _product} -> redirect(conn, to: "/")
      {:error, changeset} -> render(conn, :new, changeset: changeset)
    end
  end
end
