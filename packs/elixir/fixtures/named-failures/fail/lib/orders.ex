defmodule Shop.Orders do
  @moduledoc "Who may do what with an order, and how one is read from text."

  def delete(%{id: id}, %{owner_id: id, state: :open} = order), do: {:ok, order}
  def delete(%{id: id}, %{owner_id: id}), do: {:error, :already_sent}
  def delete(_user, _order), do: {:error, :not_allowed}

  def validate(%{quantity: quantity} = order) when quantity > 0, do: {:ok, order}
  def validate(_order), do: {:error, :empty}

  def parse(text) do
    case Integer.parse(text) do
      {quantity, ""} -> {:ok, %{quantity: quantity}}
      _other -> {:error, :not_a_number}
    end
  end

  def parse!(text) do
    case parse(text) do
      {:ok, order} -> order
      {:error, reason} -> raise "cannot read the order: #{reason}"
    end
  end

  def parser_for(:text), do: {:ok, &parse/1}
  def parser_for(_format), do: {:error, :unknown_format}

  def read(text), do: %{text: text, parse_result: parse(text)}
end
