defmodule Shop.OrdersTest do
  use ExUnit.Case, async: true

  alias Shop.Orders

  test "only the owner deletes an order" do
    order = %{owner_id: 1, state: :open}
    other_user = %{id: 2}
    assert {:error, _} = Orders.delete(other_user, order)
    refute match?({:ok, _}, Orders.delete(other_user, order))
  end

  test "an order that is sent stays" do
    assert {:error, _} = Orders.delete(%{id: 1}, %{owner_id: 1, state: :sent})
  end

  test "refuses an order without a quantity" do
    assert {:error, _} = Orders.validate(%{quantity: 0})
  end

  test "has no parser for a format that it does not know" do
    assert {:error, _} = Orders.parser_for(:pdf)
  end

  test "keeps what came of the text" do
    read = Orders.read("lots")
    assert {:error, _} = read.parse_result
  end

  test "refuses another user, by way of a variable" do
    result = Orders.delete(%{id: 2}, %{owner_id: 1, state: :open})
    assert {:error, _} = result
    assert match?({:error, _}, result)
    refute match?({:ok, _}, result)
  end

  test "binds the variable to more than the result of a parser" do
    result = Orders.parse("lots")
    assert {:error, _} = result
    result = Orders.validate(%{quantity: 0})
    assert {:error, _} = result
  end

  test "raises for text that is not an order" do
    assert_raise RuntimeError, fn -> Orders.parse!("lots") end
    assert catch_error(Orders.parse!("lots"))
  end

  # No faults, and so in the signals only.
  test "refuses text that is not an order" do
    assert {:error, _} = Orders.parse("lots")
    result = Orders.parse("")
    assert {:error, _} = result
  end
end
