defmodule Shop.PriceTest do
  use ExUnit.Case, async: true

  test "doubles a price" do
    assert Shop.Price.double(2) == 4
  end
end
