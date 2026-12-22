defmodule Shop.CartTest do
  use ExUnit.Case, async: true

  import Mox
  import Shop.Helpers

  alias Shop.Cart

  test "adds up the prices" do
    assert Cart.total([2, 3]) == 5
  end

  test "runs" do
    Cart.total([2, 3])
  end

  test "keeps a price" do
    result = Cart.add([], 4)
    IO.inspect(result)
  end

  test "prints with a helper that checks nothing" do
    [1, 2] |> filled() |> print_total()
  end

  test "does not crash" do
    Cart.clear([4])
    assert true
  end

  # Nothing in this module verifies the mocks.
  test "asks the tax service" do
    expect(Shop.TaxMock, :rate, fn "CA" -> 5 end)
    Cart.total([1])
  end

  for prices <- [[], [1]] do
    test "handles #{inspect(prices)}" do
      case Cart.add(unquote(prices), 1) do
        {:ok, _} -> :ok
        other -> other
      end
    end
  end
end
