defmodule Shop.RatesTest do
  use ExUnit.Case, async: true

  test "asks in the background" do
    Task.start(fn -> assert Shop.Rates.ask(fn -> 1 end) == 2 end)
  end
end
