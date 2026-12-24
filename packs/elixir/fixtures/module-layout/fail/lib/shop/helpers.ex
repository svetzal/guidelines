defmodule Shop.Order do
  def count(lines), do: total(lines)

  defp total(lines), do: length(lines)

  def empty?(lines), do: total(lines) == 0
end

defmodule Shop.Customer do
  defstruct [:name]
end
