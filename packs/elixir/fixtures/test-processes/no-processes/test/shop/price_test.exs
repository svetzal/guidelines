defmodule Shop.PriceTest do
  use ExUnit.Case, async: true

  test "adds the lines" do
    assert Shop.Price.total([%{price: 2, count: 3}]) == 6
  end
end
