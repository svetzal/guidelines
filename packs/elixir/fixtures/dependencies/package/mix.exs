defmodule Shop.MixProject do
  use Mix.Project

  def project do
    [
      app: :shop,
      version: "0.1.0",
      package: [licenses: ["MIT"]],
      deps: deps()
    ]
  end

  defp deps do
    [
      {:jason, "~> 1.4"},
      {:money, github: "example/money"},
      {:datix, "~> 0.3"}
    ]
  end
end
