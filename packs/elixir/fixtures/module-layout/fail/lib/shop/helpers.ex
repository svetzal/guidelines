defmodule Shop.Order do
  def count(lines), do: length(lines)

  # Only `label/1` uses it, on the other side of `empty?/1`.
  defp money(cents), do: "$#{div(cents, 100)}"

  def empty?(lines), do: count(lines) == 0

  def label(cents), do: "Total: " <> rounded(cents)

  defp rounded(cents), do: cents |> money() |> String.trim()
end

defmodule Shop.Customer do
  defstruct [:name]
end
