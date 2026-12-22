defmodule Shop.Rates do
  def refresh(source), do: Task.start(source)
end
