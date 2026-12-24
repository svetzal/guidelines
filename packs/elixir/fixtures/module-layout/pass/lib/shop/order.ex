defmodule Shop.Order do
  @moduledoc "An order and its lines."

  defmodule Line do
    defstruct [:sku, :count]
  end

  def new(lines), do: {:order, lines}

  def count({:order, lines}), do: lines |> Enum.map(&line_count/1) |> Enum.sum()

  defp line_count(line), do: line.count
end
