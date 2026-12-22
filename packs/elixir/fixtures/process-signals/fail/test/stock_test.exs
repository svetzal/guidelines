defmodule Shop.StockTest do
  use ExUnit.Case, async: true

  alias Shop.{Stock, Waiting}

  setup do
    stock = start_supervised!({Stock, 2})
    :timer.sleep(10)
    %{stock: stock}
  end

  test "sells one", %{stock: stock} do
    GenServer.cast(stock, :sell)
    Process.sleep(100)
    assert GenServer.call(stock, :count) == 1
  end

  test "settles", %{stock: stock} do
    Waiting.settle()
    assert GenServer.call(stock, :count) == 2
  end

  test "waits with a receive that gets nothing", %{stock: stock} do
    receive do
    after
      100 -> :ok
    end

    assert GenServer.call(stock, :count) == 2
  end

  test "asks whether it is still alive", %{stock: stock} do
    GenServer.stop(stock)
    assert Waiting.until(fn -> not Process.alive?(stock) end)
  end

  test "asks again in a loop", %{stock: stock} do
    GenServer.stop(stock)

    assert Enum.any?(1..20, fn _ ->
             Process.sleep(10)
             not Process.alive?(stock)
           end)
  end
end
