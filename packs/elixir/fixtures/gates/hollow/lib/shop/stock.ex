defmodule Shop.Stock do
  # credo:disable-for-next-line Credo.Check.Refactor.CyclomaticComplexity
  def left(count, sold), do: count - sold

  # The names come from the supplier.
  # credo:disable-for-next-line Credo.Check.Readability.FunctionNames
  def leftOver(count), do: count
end
