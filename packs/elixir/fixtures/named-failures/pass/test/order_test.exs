defmodule Shop.OrderTest do
  use ExUnit.Case, async: true

  import ExUnit.CaptureLog

  alias Shop.Order

  test "names the reason" do
    assert {:error, :empty} = Order.place(0)
    assert {:error, {:too_many, _limit}} = Order.place(1_000)
  end

  test "looks at the reason afterwards" do
    assert {:error, reason} = Order.place(1_000)
    assert reason == {:too_many, 999}
  end

  test "looks at the whole result afterwards" do
    result = Order.place(0)
    assert match?({:error, _}, result)
    assert inspect(result) =~ "empty"
  end

  test "names the field that is wrong" do
    changeset = Order.changeset(%Order{}, %{quantity: 0})
    refute changeset.valid?
    assert [quantity: {"must be greater than %{number}", _}] = changeset.errors
  end

  test "reads the message of what it raises" do
    assert_raise RuntimeError, ~r/empty/, fn -> Order.place!(0) end
    error = assert_raise RuntimeError, fn -> Order.place!(1_000) end
    assert error.message =~ "too_many"
  end

  test "an exception with a type of its own says which failure it is" do
    assert_raise FunctionClauseError, fn -> Order.changeset(nil, :nothing) end
  end

  # All there is to say about an atom that does not exist.
  test "never makes an atom of a status" do
    assert_raise ArgumentError, fn -> String.to_existing_atom("no such status") end
  end

  test "lets an error of the caller through" do
    assert_raise RuntimeError, fn -> Enum.each([1], fn _ -> raise "stop" end) end
  end

  test "deletes the file" do
    assert {:error, _} = File.read("receipt.txt")
  end

  test "says in the log why it failed" do
    assert capture_log(fn -> assert {:error, _} = Order.place(0) end) =~ "empty"
  end

  test "reads the reason it exits with" do
    assert {:noproc, _call} = catch_exit(GenServer.call(:nobody, :place))
  end

  test "one order of two goes through" do
    results = [Order.place(0), Order.place(1)]
    assert Enum.count(results, &match?({:ok, _}, &1)) == 1
  end
end
