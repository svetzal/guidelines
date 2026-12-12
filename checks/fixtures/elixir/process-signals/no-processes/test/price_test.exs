defmodule Shop.PriceTest do
  use ExUnit.Case, async: true

  test "adds the tax" do
    assert Shop.Price.with_tax(0) == 0
  end
end
