defmodule Shop.MixProject do
  use Mix.Project

  def project do
    [
      app: :shop,
      version: "0.1.0",
      dialyzer: [plt_file: {:no_warn, "priv/plts/shop.plt"}],
      deps: deps()
    ]
  end

  defp deps do
    []
  end
end
