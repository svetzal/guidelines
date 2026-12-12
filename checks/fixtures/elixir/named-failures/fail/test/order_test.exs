defmodule Shop.OrderTest do
  use ExUnit.Case, async: true

  alias Shop.Order

  test "refuses an empty order" do
    assert {:error, _} = Order.place(0)
  end

  test "refuses a large order" do
    assert {:error, _reason} = Order.place(1_000)
    assert match?({:error, _}, Order.place(1_000))
    refute match?({:ok, _}, Order.place(1_000))
  end

  test "refuses, without an assertion" do
    {:error, _} = Order.place(0)
  end

  test "refuses a result that nothing else looks at" do
    result = Order.place(0)
    assert {:error, _} = result
  end

  test "is not valid" do
    refute Order.changeset(%Order{}, %{quantity: 0}).valid?
  end

  test "raises" do
    assert_raise RuntimeError, fn -> Order.place!(0) end
  end

  test "stops" do
    assert catch_error(Order.place!(0))
    catch_exit(GenServer.call(:nobody, :place))
  end

  test "names the reason" do
    assert {:error, :empty} = Order.place(0)
  end
end
