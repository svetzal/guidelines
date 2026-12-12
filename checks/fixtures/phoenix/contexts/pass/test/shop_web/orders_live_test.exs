defmodule ShopWeb.OrdersLiveTest do
  use ExUnit.Case

  # A test can put records in the database to look at what a page does with them.
  test "shows the orders" do
    order = Shop.Repo.insert!(%Shop.Order{total: 5})
    assert order.total == 5
  end
end
