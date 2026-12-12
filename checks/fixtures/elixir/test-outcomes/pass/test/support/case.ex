defmodule Shop.Case do
  @moduledoc "The case template of the suite. It verifies the mocks and brings in the helpers."

  use ExUnit.CaseTemplate

  using do
    quote do
      import Mox
      import Shop.CartHelpers

      alias Shop.Cart, as: Basket

      setup :verify_on_exit!
    end
  end
end

defmodule Shop.CartHelpers do
  @moduledoc false

  import ExUnit.Assertions

  alias Shop.Cart

  def check_total(prices, total), do: compare(Cart.total(prices), total)

  defp compare(actual, expected), do: assert(actual == expected)
end
