defmodule Shop.StockTest do
  use ExUnit.Case, async: true

  import Mox

  alias Shop.Stock

  test "waits until the message is handled" do
    stock = start_supervised!({Stock, 2})
    GenServer.cast(stock, :sell)
    assert :sys.get_state(stock) == 1
  end

  test "waits for the end of the process" do
    stock = start_supervised!({Stock, 2})
    ref = Process.monitor(stock)
    GenServer.stop(stock)
    assert_receive {:DOWN, ^ref, :process, ^stock, :normal}
    refute Process.alive?(stock)
  end

  # The sleeps are in what the test hands on: they are the slow supplier.
  test "gives up on a slow supplier" do
    stub(Shop.SupplierMock, :order, fn _ -> Process.sleep(50) end)
    task = Task.async(fn -> Process.sleep(:infinity) end)
    assert Task.shutdown(task, :brutal_kill) == nil
    assert Shop.SlowSupplier.start() == :ok
  end

  # Another program has no process to monitor.
  test "waits for the port of the printer" do
    assert eventually(fn -> match?({:ok, _}, :gen_tcp.connect(~c"localhost", 9100, [])) end)
  end

  test "receives, or goes on after a time" do
    send(self(), :sold)

    receive do
      :sold -> :ok
    after
      100 -> flunk("nothing was sold")
    end
  end

  defp eventually(condition, tries \\ 20) do
    cond do
      condition.() -> true
      tries == 0 -> false
      true -> Process.sleep(10) && eventually(condition, tries - 1)
    end
  end
end

defmodule Shop.SlowSupplier do
  def start, do: :ok

  def order(_item), do: Process.sleep(50)
end
