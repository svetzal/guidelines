defmodule Shop.Report do
  def lines(orders) do
    Enum.reduce(orders, [], fn order, lines -> lines ++ [order.sku] end)
  end

  def by_day(orders) do
    Enum.reduce(orders, %{}, fn order, days ->
      Map.update(days, order.day, [order], &(&1 ++ [order]))
    end)
  end

  def names([], names), do: names
  def names([order | rest], names), do: names(rest, names ++ [order.name])

  def notes(orders) do
    Enum.reduce(orders, [], fn order, notes -> notes ++ order.notes end)
  end

  def codes([], codes), do: codes
  def codes([order | rest], codes), do: codes(rest, codes ++ order.codes)
end
