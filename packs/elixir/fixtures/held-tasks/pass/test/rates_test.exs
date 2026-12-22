defmodule Shop.RatesTest do
  use ExUnit.Case, async: true

  # ExUnit ends a test that takes too long, and the task with it.
  test "asks every source" do
    task = Task.async(fn -> Shop.Rates.ask_all([fn -> 1 end]) end)
    assert Task.await(task, :infinity) == [1]
  end

  test "a process can be gone" do
    pid = spawn(fn -> :ok end)
    ref = Process.monitor(pid)
    assert_receive {:DOWN, ^ref, :process, ^pid, _reason}
  end
end
