defmodule Shop.QuantityTest do
  use ExUnit.Case, async: true

  import Shop.Quantity, only: [parse_range: 1]

  alias Shop.Quantity

  # For a parser, "it is refused" is often the whole outcome.
  test "refuses what is not a quantity" do
    assert {:error, _} = Quantity.parse("0")
    assert {:error, _reason} = "lots" |> Quantity.parse()
    assert match?({:error, _}, Quantity.parse("-2"))
    refute match?({:ok, _}, Quantity.parse(""))
  end

  test "refuses what is not a range" do
    assert {:error, _} = parse_range("3")
    {:error, _} = parse_range("3-lots")
  end

  test "refuses with any parser" do
    for parser <- [Quantity], do: assert({:error, _} = parser.parse("lots"))
  end

  test "names the reason" do
    assert {:error, :not_a_quantity} = Quantity.parse("lots")
  end

  test "a date has one way to be wrong" do
    assert {:error, _} = Date.from_iso8601("soon")
  end

  test "refuses, by way of a variable" do
    result = Quantity.parse("lots")
    assert {:error, _} = result
    assert match?({:error, _}, result)
    refute match?({:ok, _}, result)
  end

  test "looks at the result of a parser elsewhere" do
    result = Quantity.parse("lots")
    assert {:error, _} = result
    assert inspect(result) =~ "not_a_quantity"
  end
end
