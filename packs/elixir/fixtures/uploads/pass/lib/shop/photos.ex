defmodule Shop.Photos do
  def store(bytes, type), do: {Base.encode16(:crypto.hash(:sha256, bytes)), type}
end
