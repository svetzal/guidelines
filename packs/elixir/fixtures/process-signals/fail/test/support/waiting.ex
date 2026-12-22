defmodule Shop.Waiting do
  @moduledoc false

  import Process, only: [sleep: 1]

  def settle, do: sleep(50)

  def until(condition, tries \\ 20)
  def until(_condition, 0), do: false

  def until(condition, tries) do
    if condition.() do
      true
    else
      sleep(10)
      until(condition, tries - 1)
    end
  end
end
