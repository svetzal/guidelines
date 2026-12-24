defmodule Shop.Report do
  def lines(orders) do
    orders
    |> Enum.reduce([], fn order, lines -> [line(order) | lines] end)
    |> Enum.reverse()
  end

  # One more at the end, one time.
  def with_total(lines, total), do: lines ++ [total]

  # The code lists what goes round, so it cannot grow.
  def heads(row) do
    Enum.reduce([:sku, :price], [], fn key, heads -> heads ++ [row[key]] end)
  end

  # What ends the loop is added one time.
  def until_empty(orders) do
    Enum.reduce_while(orders, [], fn
      nil, lines -> {:halt, lines ++ ["end"]}
      order, lines -> {:cont, [line(order) | lines]}
    end)
  end

  defp line(order), do: order.sku
end
