defmodule Shop.Image do
  @moduledoc "Says what the first bytes of a file are."

  def type(<<0x89, "PNG", _rest::binary>>), do: {:ok, "image/png"}
  def type(<<0xFF, 0xD8, _rest::binary>>), do: {:ok, "image/jpeg"}
  def type(_other), do: :error
end
