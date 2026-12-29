defmodule Shop.Order do
  @moduledoc "An order and its lines."

  defmodule Line do
    defstruct [:sku, :count]
  end

  def new(lines), do: {:order, lines}

  def count({:order, lines}), do: lines |> Enum.map(&line_count/1) |> Enum.sum()

  defp line_count(line), do: line.count

  def summary(assigns) do
    ~H"""
    <.heading text={title(@order)} />
    """
  end

  # Only the template above uses these two.
  defp heading(assigns), do: ~H"<h2>{@text}</h2>"
  defp title(order), do: "Order of #{count(order)}"

  def save(order), do: logged(fn -> write(order) end)

  # `save/1` uses it through the helper at the bottom.
  defp entry(result), do: {:saved, result}

  # It stands right above the function that uses it.
  defp empty({:order, lines}), do: lines == []

  def remove(order), do: logged(fn -> if empty(order), do: :ok, else: write(order) end)

  # Several of the functions above share these.
  defp logged(write), do: entry(write.())
  defp write(order), do: {:ok, order}
end
