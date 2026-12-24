defmodule Shop.MixProject do
  use Mix.Project

  def project do
    [
      app: :shop,
      version: "0.1.0",
      deps: deps()
    ]
  end

  defp deps do
    [
      {:phoenix, "~> 1.8"},
      {:postgrex, ">= 0.0.0"},
      {:jason, "~> 1.4 or >= 2.0.0"},
      {:timex, "~> 3.7"},
      {:distillery, "~> 2.1"}
    ]
  end
end
