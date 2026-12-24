defmodule Shop.BasketTest do
  use ExUnit.Case, async: true

  test "keeps what is put in it" do
    basket = start_supervised!({Shop.Basket, [:tea]})
    assert :sys.get_state(basket) == [:tea]
  end

  describe "start_link/1" do
    # The start itself is what this is about: a question.
    test "takes the first items" do
      assert {:ok, _basket} = Shop.Basket.start_link([:tea])
    end
  end
end
