defmodule Shop.CartTest do
  use Shop.Case, async: true
  use ExUnitProperties

  alias Shop.Cart

  doctest Cart

  test "adds up the prices" do
    assert Cart.total([2, 3]) == 5
  end

  test "keeps a price, by the shape of the answer" do
    {:ok, [4]} = Cart.add([], 4)
  end

  test "clears" do
    :ok = Cart.clear([4])
  end

  test "checks the total with a helper of the case template" do
    check_total([2, 3], 5)
  end

  test "checks every total with a helper that it hands on" do
    Enum.each([{[1], 1}, {[1, 2], 3}], &matches_total/1)
  end

  test "asks the tax service once" do
    expect(Shop.TaxMock, :rate, fn "CA" -> 5 end)
    Basket.total([Shop.TaxMock.rate("CA")])
  end

  test "has an answer for every kind of price" do
    case Cart.add([], 0) do
      {:error, :not_a_price} -> :ok
    end
  end

  test "reads the first price, which raises when there is none" do
    Enum.fetch!([4], 0)
  end

  test "waits for the receipt" do
    send(self(), :receipt)

    receive do
      :receipt -> :ok
    end
  end

  property "a total is never below zero" do
    check all(prices <- list_of(positive_integer())) do
      refute Cart.total(prices) < 0
    end
  end

  test "every line has a price" do
    [1, 2] |> Cart.lines() |> Enum.map(& &1.price) |> Enum.each(&assert/1)
  end

  @tag :skip
  test "gives a discount" do
    Cart.total([1])
  end

  @tag skip: "there are no coupons yet"
  test "takes a coupon" do
    Cart.total([1])
  end

  defp matches_total({prices, total}), do: check_total(prices, total)
end

defmodule Shop.PageTest do
  use ExUnit.Case, async: true

  import Phoenix.ConnTest
  import Phoenix.LiveViewTest

  @endpoint ShopWeb.Endpoint

  test "answers" do
    build_conn() |> get("/cart") |> html_response(200)
  end

  test "has a button that adds a price", %{view: view} do
    view |> element("#add") |> render_click()
  end
end

defmodule Shop.ReceiptTest do
  use ExUnit.Case, async: true
  # A package that this repository does not hold, so its macros could assert.
  use Printed.SnapshotCase

  test "prints the receipt" do
    receipt_looks_like("receipt.txt", Shop.Cart.total([1]))
  end
end
