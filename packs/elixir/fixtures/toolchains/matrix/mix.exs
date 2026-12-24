defmodule Shop.MixProject do
  use Mix.Project

  def project do
    [
      app: :shop,
      version: "0.1.0",
      elixir: ">= 1.15.0 and < 2.0.0",
      deps: deps()
    ]
  end

  defp deps do
    []
  end
end
