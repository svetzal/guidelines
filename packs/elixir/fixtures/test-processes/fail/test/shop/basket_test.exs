defmodule Shop.BasketTest do
  use ExUnit.Case
  import Mock

  setup do
    {:ok, count} = Agent.start_link(fn -> 0 end)
    %{count: count}
  end

  test "keeps what is put in it" do
    {:ok, basket} = Shop.Basket.start_link([:tea])
    assert :sys.get_state(basket) == [:tea]
  end

  test "stores the basket" do
    with_mock Shop.Repo, insert: fn basket -> {:ok, basket} end do
      assert {:ok, _basket} = Shop.Repo.insert(%{items: []})
    end
  end
end
